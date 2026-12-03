from geopy.distance import geodesic

MAX_GAP_S = 10
SMOOTH_WINDOW_S = 5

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


def smooth_positions(points):
    intervals = sorted((points[i]["time"] - points[i - 1]["time"]).total_seconds() for i in range(1, len(points)))
    typical_interval = max(intervals[len(intervals) // 2], 1.0)
    half = max(1, round(SMOOTH_WINDOW_S / typical_interval)) // 2

    segments = [[0]]
    for i in range(1, len(points)):
        if (points[i]["time"] - points[i - 1]["time"]).total_seconds() > MAX_GAP_S:
            segments.append([])
        segments[-1].append(i)

    smoothed = [None] * len(points)
    for segment in segments:
        for k, i in enumerate(segment):
            window = segment[max(0, k - half):k + half + 1]
            smoothed[i] = (
                sum(points[j]["lat"] for j in window) / len(window),
                sum(points[j]["lon"] for j in window) / len(window),
            )
    return smoothed


class Runner:
    def __init__(self, name, points, transform, color):
        self.name = name
        self.color = color
        self.processed_points = []
        start_time = points[0]["time"]
        smoothed = smooth_positions(points)
        distance_total = 0.0

        for i in range(len(points)):
            p = points[i]
            x, y = transform.gps_to_pixel(p["lat"], p["lon"])
            speed_kmh = 0.0

            if i > 0:
                distance = geodesic(smoothed[i - 1], smoothed[i]).meters
                distance_total += distance
                time_diff = (p["time"] - points[i - 1]["time"]).total_seconds() / 3600.0
                if time_diff > 0:
                    speed_kmh = distance / 1000.0 / time_diff

            self.processed_points.append({
                "t": (p["time"] - start_time).total_seconds(),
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
