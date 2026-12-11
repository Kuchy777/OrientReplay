from bisect import bisect_right
import tkinter as tk
from tkinter import ttk
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.ticker import FuncFormatter
from core.track import MAX_GAP_S, SPEED_CLASSES, SPEED_UNIT, speed_value

SERIES = {"speed": "Prędkość" if SPEED_UNIT == "km/h" else "Tempo", "ele": "Wysokość", "hr": "Tętno","atemp": "Temperatura"}
UNITS = {"speed": SPEED_UNIT, "ele": "m", "hr": "ud/min", "atemp": "°C"}


def available_series(runners):
    return [key for key in SERIES if key == "speed" or any(key in r.available for r in runners)]


def series(runner, key):
    points = runner.processed_points
    times, values = [], []
    for i, p in enumerate(points):
        times.append(p["t"] / 60)
        value = p[key]
        if i == 0 or p["t"] - points[i - 1]["t"] > MAX_GAP_S or value is None:
            values.append(float("nan"))
        elif key == "speed":
            values.append(speed_value(value))
        else:
            values.append(value)
    return times, values


def plot_series(ax, runners, key, end, **line_options):
    lines = []
    for runner in runners:
        times, values = series(runner, key)
        lines += ax.plot(times, values, color=runner.color, label=runner.name, **line_options)
    ax.set_xlim(0, max(end, 1) / 60)
    ax.set_ylabel(f"{SERIES[key]} [{UNITS[key]}]")
    ax.grid(alpha=0.3)
    if key == "speed":
        _draw_zones(ax)
    return lines


def _draw_zones(ax):
    bottom, top = ax.get_ylim()
    if SPEED_UNIT == "km/h":
        bottom = 0.0
    lower = 0.0
    for limit, color, _ in SPEED_CLASSES:
        y1, y2 = sorted((speed_value(lower), speed_value(limit)))
        if y1 < top and y2 > bottom:
            ax.axhspan(max(y1, bottom), min(y2, top), color=color, alpha=0.12, zorder=0)
        lower = limit
    if SPEED_UNIT == "km/h":
        ax.set_ylim(bottom, top)
    else:
        ax.set_ylim(top, bottom)  
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{round(v * 60) // 60}:{round(v * 60) % 60:02d}"))


def show_chart_window(master, runners, key, end):
    window = tk.Toplevel(master)
    window.title(f"Wykres – {SERIES[key].lower()}")
    figure = Figure(figsize=(9, 4), dpi=100)
    ax = figure.add_subplot()
    plot_series(ax, runners, key, end, linewidth=1.2)
    ax.set_xlabel("Czas [min]")
    ax.legend(loc="upper right")
    figure.tight_layout()

    canvas = FigureCanvasTkAgg(figure, master=window)
    NavigationToolbar2Tk(canvas, window)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
    canvas.draw()


class ChartStrip(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.runners = []
        self.end = 0.0
        self.progress = []
        self.elapsed = None

        self.choice = tk.StringVar(value=SERIES["speed"])
        self.combo = ttk.Combobox(self, textvariable=self.choice, state="readonly", width=12)
        self.combo.pack(side=tk.LEFT, anchor="n", padx=6, pady=6)
        self.combo.bind("<<ComboboxSelected>>", lambda event: self.plot(self.runners, self.end))

        self.figure = Figure(figsize=(6, 1.1), dpi=100, layout="constrained")
        self.ax = self.figure.add_subplot()
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        self.canvas.get_tk_widget().pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.plot([], 0.0)

    def key(self):
        return next(key for key, name in SERIES.items() if name == self.choice.get())

    def plot(self, runners, end):
        self.runners, self.end = runners, end
        keys = available_series(runners)
        self.combo.configure(values=[SERIES[key] for key in keys])
        if self.key() not in keys:
            self.choice.set(SERIES["speed"])

        self.ax.clear()
        lines = plot_series(self.ax, runners, self.key(), end, linewidth=1, alpha=0.3)
        self.ax.tick_params(labelsize=8)
        self.ax.yaxis.label.set_size(8)
        self.progress = [(self.ax.plot([], [], color=line.get_color(), linewidth=1.5)[0], *line.get_data())
                         for line in lines]
        self.cursor = self.ax.axvline(0, color="black", linewidth=1)
        self.elapsed = None

    def set_time(self, elapsed):
        if elapsed == self.elapsed:
            return
        self.elapsed = elapsed
        minutes = elapsed / 60
        for line, times, values in self.progress:
            i = bisect_right(times, minutes)
            line.set_data(times[:i], values[:i])
        self.cursor.set_xdata([minutes, minutes])
        self.canvas.draw_idle()