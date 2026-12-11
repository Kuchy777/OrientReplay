from bisect import bisect_right
from geopy.distance import geodesic
from core.config import CONFIG

MAX_GAP_S = CONFIG["max_gap_s"]
SPEED_WINDOW_S = CONFIG["speed_window_s"]
SPEED_CLASSES = CONFIG["speed_zones"]
SPEED_UNIT = CONFIG["speed_unit"]
DATA_FIELDS = ("ele", "hr", "atemp")
PACE_MAX = 30.0  


def speed_color(speed):
    for limit, color, _ in SPEED_CLASSES:
        if speed < limit:
            return color


def speed_value(speed_kmh):
    if SPEED_UNIT == "km/h":
        return speed_kmh
    return 60 / speed_kmh if speed_kmh > 60 / PACE_MAX else PACE_MAX


def format_speed(speed_kmh):
    if SPEED_UNIT == "km/h":
        return f"{speed_kmh:g}"
    seconds = round(speed_value(speed_kmh) * 60)
    return f"{seconds // 60}:{seconds % 60:02d}"


def zone_labels():
    slower, faster = ("<", ">") if SPEED_UNIT == "km/h" else (">", "<")
    labels = []
    lower = 0.0
    for limit, _, name in SPEED_CLASSES:
        if lower == 0:
            text = f"{slower} {format_speed(limit)}"
        elif limit == float("inf"):
            text = f"{faster} {format_speed(lower)}"
        else:
            text = f"{format_speed(lower)} – {format_speed(limit)}"
        labels.append(f"{text} {SPEED_UNIT} ({name})")
        lower = limit
    return labels


def format_time(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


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
    def __init__(self, name, points, transform, color, path=None):
        self.name = name
        self.color = color
        self.path = path
        self.processed_points = []
        times = [(p["time"] - points[0]["time"]).total_seconds() for p in points]
        windows = speed_windows(times)
        distance_total = 0.0

        for i, p in enumerate(points):
            x, y = transform.gps_to_pixel(p["lat"], p["lon"])
            a, b = windows[i]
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
                "speed": speed_kmh,
                "time": p["time"],
                "lat": p["lat"],
                "lon": p["lon"],
                **{key: p.get(key) for key in DATA_FIELDS},
            })

        self.times = times
        self.available = {key for key in DATA_FIELDS
                          if any(p[key] is not None for p in self.processed_points)}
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

    def index_at(self, elapsed):
        return max(bisect_right(self.times, elapsed) - 1, 0)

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