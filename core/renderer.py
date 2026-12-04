from geopy.distance import geodesic

MAX_GAP_S = 10
SPEED_WINDOW_S = 5

SPEED_CLASSES = [
    (4.0, "green", "< 4 km/h (marsz)"),
    (8.0, "yellow", "4 - 8 km/h (trucht)"),
    (12.0, "orange", "8 - 12 km/h (bieg)"),
    (16.0, "red", "12 - 16 km/h (szybki bieg)"),
    (float("inf"), "purple", "> 16 km/h (sprint)"),
]


def speed_color(speed):
    for limit, color, _ in SPEED_CLASSES:
        if speed < limit:
            return color


def speed_windows(times):
    segments = [[0]]
    for i in range(1, len(times)):
        if times[i] - times[i - 1] > MAX_GAP_S:
            segments.append([])
        segments[-1].append(i)

    windows = [None] * len(times)
    for segment in segments:
        for i in segment:
            before = [j for j in segment if times[j] <= times[i] - SPEED_WINDOW_S / 2]
            after = [j for j in segment if times[j] >= times[i] + SPEED_WINDOW_S / 2]
            windows[i] = (before[-1] if before else segment[0], after[0] if after else segment[-1])
    return windows


class Runner:
    def __init__(self, name, points, transform, color):
        self.name = name
        self.color = color
        self.processed_points = []
        times = [(p["time"] - points[0]["time"]).total_seconds() for p in points]
        windows = speed_windows(times)
        distance_total = 0.0

        for i, p in enumerate(points):
            x, y = transform.gps_to_pixel(p["lat"], p["lon"])
            a, b = windows[i]
            if a == b and i > 0:
                a, b = i - 1, i
            speed_kmh = 0.0
            if b > a and times[b] > times[a]:
                distance = geodesic((points[a]["lat"], points[a]["lon"]), (points[b]["lat"], points[b]["lon"])).meters
                speed_kmh = distance / (times[b] - times[a]) * 3.6

            if i > 0:
                dt = times[i] - times[i - 1]
                if dt > MAX_GAP_S:
                    distance_total += geodesic((points[i - 1]["lat"], points[i - 1]["lon"]), (p["lat"], p["lon"])).meters
                else:
                    distance_total += speed_kmh / 3.6 * dt

            self.processed_points.append({
                "t": times[i],
                "coords": (x, y),
                "speed": speed_kmh
            })

        self.duration = self.processed_points[-1]["t"]
        self.distance = distance_total
        self._compute_stats()

    def _compute_stats(self):
        self.zone_time = {color: 0.0 for _, color, _ in SPEED_CLASSES}
        self.gap_count = 0
        self.gap_time = 0.0

        for i in range(1, len(self.processed_points)):
            dt = self.processed_points[i]["t"] - self.processed_points[i - 1]["t"]
            if dt > MAX_GAP_S:
                self.gap_count += 1
                self.gap_time += dt
            else:
                self.zone_time[speed_color(self.processed_points[i]["speed"])] += dt

    def segments(self, elapsed, use_speed_colors):
        visible = [p for p in self.processed_points if p["t"] <= elapsed]
        if len(visible) < 2:
            return [], None

        lines = []
        current_color = None
        current_line = []

        for i in range(1, len(visible)):
            p1 = visible[i - 1]
            p2 = visible[i]
            if p2["t"] - p1["t"] > MAX_GAP_S:
                if len(current_line) >= 4:
                    lines.append((current_color, current_line))
                current_line = []
                current_color = None
                continue

            color = speed_color(p2["speed"]) if use_speed_colors else self.color

            if color == current_color and current_line:
                current_line.extend(p2["coords"])
            else:
                if len(current_line) >= 4:
                    lines.append((current_color, current_line))
                current_line = [*p1["coords"], *p2["coords"]]
                current_color = color

        if len(current_line) >= 4:
            lines.append((current_color, current_line))

        return lines, visible[-1]["coords"]

    def draw(self, canvas, elapsed, zoom_level, use_speed_colors):
        lines, position = self.segments(elapsed, use_speed_colors)
        for color, coords in lines:
            canvas.create_line([c * zoom_level for c in coords], fill=color, width=3, tags="runner_path")

        if position is not None:
            x = position[0] * zoom_level
            y = position[1] * zoom_level
            canvas.create_oval(x - 6, y - 6, x + 6, y + 6, fill=self.color, outline="black", width=2, tags="runner_path")