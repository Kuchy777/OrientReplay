import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageDraw, ImageTk
from core.gpx_parser import parse_gpx_file
from ui.calibration import CalibrationWindow
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from core.track import Runner, SPEED_CLASSES, MAX_GAP_S

RUNNER_COLORS = ["red", "blue", "magenta", "cyan", "darkorange", "black", "darkgreen", "saddlebrown"]
FRAME_MS = 100


def format_time(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


def setup_style(master):
    style = ttk.Style(master)
    if "vista" in style.theme_names():
        style.theme_use("vista")
    else:
        style.theme_use("clam")
    style.configure("Accent.TButton", font=("Segoe UI", 9, "bold"))
    style.configure("Time.TLabel", font=("Consolas", 11, "bold"))


class PlayerWindow:
    def __init__(self, master):
        self.master = master
        self.master.title("Odtwarzacz tras")
        self.master.minsize(900, 600)
        setup_style(master)

        self.original_image = None
        self.transform = None
        self.zoom_level = 1.0
        self.speed = 1
        self.is_paused = True
        self.runners = []
        self.elapsed = 0.0
        self.end = 0.0
        self._updating_timeline = False

        self._setup_ui()
        self._animate()

    #=interfejs

    def _setup_ui(self):
        toolbar = ttk.Frame(self.master, padding=(6, 6, 6, 0))
        toolbar.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(toolbar, text="Mapa / kalibracja", command=self.open_calibration).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="Wczytaj trasy", command=self.load_gpx).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(toolbar, text="Statystyki", command=self.show_stats).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="Eksport do PNG", command=self.export_png).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(toolbar, text="Wykres prędkości", command=self.show_speed_chart).pack(side=tk.LEFT, padx=(4, 0))
        playback = ttk.Frame(self.master, padding=6)
        playback.pack(side=tk.BOTTOM, fill=tk.X)
        self.play_button = ttk.Button(playback, text="▶", width=4, command=self.pause_play)
        self.play_button.pack(side=tk.LEFT)
        self.timeline = ttk.Scale(playback, from_=0, to=1, orient=tk.HORIZONTAL, command=self._on_timeline)
        self.timeline.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        self.time_label = ttk.Label(playback, text="00:00 / 00:00", style="Time.TLabel")
        self.time_label.pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(playback, text="Prędkość:").pack(side=tk.LEFT)
        speed_scale = ttk.Scale(playback, from_=1, to=60, orient=tk.HORIZONTAL, length=150,
                                command=lambda value: self.set_speed(round(float(value))))
        speed_scale.pack(side=tk.LEFT, padx=4)
        self.speed_label = ttk.Label(playback, text="1x", width=4)
        self.speed_label.pack(side=tk.LEFT)
        speed_scale.set(self.speed)

        side = ttk.Frame(self.master, padding=(0, 6, 6, 0))
        side.pack(side=tk.RIGHT, fill=tk.Y)
        runners_box = ttk.LabelFrame(side, text="Zawodnicy", padding=6)
        runners_box.pack(fill=tk.X)
        self.runner_list = tk.Listbox(runners_box, selectmode=tk.MULTIPLE, exportselection=False,
                                      width=26, height=10, activestyle="none", font=("Segoe UI", 10))
        self.runner_list.pack(fill=tk.X)
        self.runner_list.bind("<<ListboxSelect>>", lambda event: self._on_selection_change())
        ttk.Button(runners_box, text="Usuń zaznaczonych", command=self.remove_selected).pack(fill=tk.X, pady=(6, 0))

        self.legend_frame = ttk.LabelFrame(side, text="Legenda", padding=6)
        self.legend_frame.pack(fill=tk.X, pady=(10, 0))

        map_frame = ttk.Frame(self.master, padding=(6, 6, 6, 0))
        map_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_x = ttk.Scrollbar(map_frame, orient=tk.HORIZONTAL)
        scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        scroll_y = ttk.Scrollbar(map_frame, orient=tk.VERTICAL)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas = tk.Canvas(map_frame, width=900, height=620, bg="#e6e6e6", highlightthickness=0)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_x.config(command=self.canvas.xview)
        scroll_y.config(command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=scroll_x.set, yscrollcommand=scroll_y.set)
        self.map_canvas_id = self.canvas.create_image(0, 0, anchor=tk.NW)

        self.canvas.bind("<MouseWheel>", self._on_zoom)
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)

        self._update_legend()

    #=mapa i trasy

    def open_calibration(self):
        CalibrationWindow(tk.Toplevel(self.master), on_done=self.set_map)

    def set_map(self, map_image, transform):
        self.transform = transform
        self.original_image = map_image

        self.zoom_level = 1.0
        self.runners = []
        self.runner_list.delete(0, tk.END)
        self.is_paused = True
        self._update_end()

        self.photo = ImageTk.PhotoImage(self.original_image)
        self.canvas.itemconfig(self.map_canvas_id, image=self.photo)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._on_selection_change()

    def load_gpx(self):
        if self.transform is None:
            messagebox.showerror("Błąd", "Najpierw wczytaj i skalibruj mapę.")
            return

        gpx_files = filedialog.askopenfilenames(title="Wczytaj trasy", filetypes=[("Pliki GPX", "*.gpx"), ("Wszystkie pliki", "*.*")])
        if not gpx_files:
            return

        failed = []

        for gpx_file in gpx_files:
            name = os.path.splitext(os.path.basename(gpx_file))[0]
            try:
                points = [p for p in parse_gpx_file(gpx_file) if p["time"] is not None]
            except Exception:
                points = []
            if len(points) < 2:
                failed.append(name)
                continue

            color = self._next_color()
            self.runners.append(Runner(name, points, self.transform, color))
            self.runner_list.insert(tk.END, name)
            self.runner_list.itemconfig(tk.END, fg=color, selectforeground=color)
            self.runner_list.selection_set(tk.END)

        if failed:
            messagebox.showerror("Błąd", "Nie udało się wczytać tras (plik uszkodzony lub bez znaczników czasu):\n"
                                 + "\n".join(failed))
        self._update_end()
        self._on_selection_change()

    def remove_selected(self):
        indices = self.runner_list.curselection()
        if not indices:
            messagebox.showinfo("Usuń zawodników", "Zaznacz na liście zawodników do usunięcia.")
            return
        for i in sorted(indices, reverse=True):
            self.runner_list.delete(i)
            del self.runners[i]
        self._update_end()
        self._on_selection_change()

    def _next_color(self):
        used = {r.color for r in self.runners}
        for color in RUNNER_COLORS:
            if color not in used:
                return color
        return RUNNER_COLORS[len(self.runners) % len(RUNNER_COLORS)]

    def _update_end(self):
        self.end = max((r.duration for r in self.runners), default=0.0)
        self.elapsed = min(self.elapsed, self.end)
        self.timeline.configure(to=max(self.end, 1))
        self._sync_timeline()

    #odtwarzanie

    def pause_play(self):
        if not self.runners:
            return
        if self.is_paused and self.elapsed >= self.end:
            self.elapsed = 0.0
        self.is_paused = not self.is_paused
        self.play_button.config(text="▶" if self.is_paused else "⏸")

    def set_speed(self, speed):
        self.speed = speed
        self.speed_label.config(text=f"{speed}x")

    def _on_timeline(self, value):
        if self._updating_timeline:
            return
        self.elapsed = min(float(value), self.end)
        self._redraw()

    def _sync_timeline(self):
        self._updating_timeline = True
        self.timeline.set(self.elapsed)
        self._updating_timeline = False

    def _animate(self):
        if not self.is_paused:
            self.elapsed = min(self.elapsed + self.speed * FRAME_MS / 1000, self.end)
            if self.elapsed >= self.end:
                self.is_paused = True
                self.play_button.config(text="▶")
            self._sync_timeline()
        self._redraw()
        self.master.after(FRAME_MS, self._animate)

    def _selected_runners(self):
        return [self.runners[i] for i in self.runner_list.curselection()]

    def _on_selection_change(self):
        self._update_legend()
        self._redraw()

    def _redraw(self):
        self.canvas.delete("runner_path")
        selected = self._selected_runners()
        use_speed_colors = len(selected) == 1
        z = self.zoom_level
        for runner in selected:
            lines, position = runner.segments(self.elapsed, use_speed_colors)
            for color, coords in lines:
                self.canvas.create_line([c * z for c in coords], fill=color, width=3, tags="runner_path")
            if position is not None:
                x, y = position[0] * z, position[1] * z
                self.canvas.create_oval(x - 6, y - 6, x + 6, y + 6, fill=runner.color,
                                        outline="black", width=2, tags="runner_path")
        self.time_label.config(text=f"{format_time(self.elapsed)} / {format_time(self.end)}")

    #widok mapy

    def _drag_start(self, event):
        self.canvas.scan_mark(event.x, event.y)

    def _drag_move(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _on_zoom(self, event):
        if self.original_image is None:
            return
        if event.delta > 0:
            self.zoom_level *= 1.1
        else:
            self.zoom_level *= 0.9

        self.zoom_level = max(0.1, min(self.zoom_level, 5.0))

        new_size = (
            int(self.original_image.width * self.zoom_level),
            int(self.original_image.height * self.zoom_level),
        )
        resized_image = self.original_image.resize(new_size, Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(resized_image)

        self.canvas.itemconfig(self.map_canvas_id, image=self.photo)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._redraw()

    def _update_legend(self):
        for widget in self.legend_frame.winfo_children():
            widget.destroy()

        selected = self._selected_runners()
        if len(selected) == 1:
            self.legend_frame.config(text="Legenda prędkości")
            rows = [(label, color) for _, color, label in SPEED_CLASSES]
        else:
            self.legend_frame.config(text="Porównanie zawodników")
            rows = [(r.name, r.color) for r in selected]

        if not rows:
            ttk.Label(self.legend_frame, text="Zaznacz zawodników na liście.").pack(anchor="w")
        for text, color in rows:
            row = ttk.Frame(self.legend_frame)
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, bg=color, width=3, relief=tk.SOLID, bd=1).pack(side=tk.LEFT)
            ttk.Label(row, text=text).pack(side=tk.LEFT, padx=6)

    #eksport i statystyki

    def export_png(self):
        if self.original_image is None:
            messagebox.showerror("Błąd", "Najpierw wczytaj i skalibruj mapę.")
            return
        selected = self._selected_runners()
        if not selected:
            messagebox.showinfo("Eksport do PNG", "Zaznacz zawodników na liście.")
            return
        path = filedialog.asksaveasfilename(title="Eksport do PNG", defaultextension=".png",
                                            filetypes=[("Obraz PNG", "*.png")])
        
        if not path:
            return

        image = self.original_image
        if image.mode in ("RGBA", "LA", "P"):
            image = image.convert("RGBA")
            background = Image.new("RGB", image.size, "white")
            background.paste(image, mask=image.split()[-1])
            image = background
        else:
            image = image.convert("RGB")

        draw = ImageDraw.Draw(image)
        width = max(3, round(min(image.size) / 400))
        use_speed_colors = len(selected) == 1
        for runner in selected:
            lines, position = runner.segments(runner.duration, use_speed_colors)
            for color, coords in lines:
                draw.line(coords, fill=color, width=width, joint="curve")
            if position is not None:
                r = width * 2
                x, y = position
                draw.ellipse([x - r, y - r, x + r, y + r], fill=runner.color, outline="black", width=max(1, width // 2))

        try:
            image.save(path)
        except OSError as error:
            messagebox.showerror("Błąd", f"Nie udało się zapisać pliku:\n{error}")
            return
        messagebox.showinfo("Eksport do PNG", f"Zapisano obraz:\n{path}")

    def show_stats(self):
        if not self.runners:
            messagebox.showinfo("Statystyki", "Najpierw wczytaj trasy.")
            return

        window = tk.Toplevel(self.master)
        window.title("Statystyki biegu")

        zones = [label.split(" (")[1].rstrip(")") for _, _, label in SPEED_CLASSES]
        columns = ["Zawodnik", "Czas", "Dystans [km]", "Tempo [min/km]", "Prędkość [km/h]"] + [f"{z} [%]" for z in zones] + ["Przerwy GPS"]
        table = ttk.Treeview(window, columns=columns, show="headings", height=len(self.runners))
        for column in columns:
            table.heading(column, text=column)
            table.column(column, anchor=tk.CENTER, width=110 if column == "Zawodnik" else 95)
        table.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        for runner in self.runners:
            if runner.distance == 0 or runner.duration == 0:
                continue
            moving_time = max(runner.duration - runner.gap_time, 1)
            pace = runner.duration / (runner.distance / 1000)
            zone_percent = [f"{runner.zone_time[color] / moving_time * 100:.0f}" for _, color, _ in SPEED_CLASSES]
            gaps = f"{runner.gap_count} ({runner.gap_time:.0f} s)" if runner.gap_count else "brak"
            values = [
                runner.name,
                format_time(runner.duration),
                f"{runner.distance / 1000:.2f}",
                f"{int(pace // 60)}:{int(pace % 60):02d}",
                f"{runner.distance / runner.duration * 3.6:.1f}",
            ] + zone_percent + [gaps]
            table.insert("", tk.END, values=values, tags=(runner.color,))
            table.tag_configure(runner.color, foreground=runner.color)

    def show_speed_chart(self):
        selected = self._selected_runners()
        if not selected:
            messagebox.showinfo("Wykres prędkości", "Zaznacz zawodników na liście.")
            return

        window = tk.Toplevel(self.master)
        window.title("Wykres prędkości")
        figure = Figure(figsize=(9, 4), dpi=100)
        ax = figure.add_subplot()

        for runner in selected:
            points = runner.processed_points
            times = [p["t"] / 60 for p in points]
            speeds = [float("nan") if i == 0 or points[i]["t"] - points[i - 1]["t"] > MAX_GAP_S else p["speed"]
                      for i, p in enumerate(points)]
            ax.plot(times, speeds, color=runner.color, linewidth=1.2, label=runner.name)

        top = ax.get_ylim()[1]
        lower = 0.0
        for limit, color, _ in SPEED_CLASSES:
            ax.axhspan(lower, min(limit, top), color=color, alpha=0.12, zorder=0)
            lower = limit
        ax.set_ylim(0, top)
        ax.set_xlim(0, self.end / 60)
        ax.set_xlabel("Czas [min]")
        ax.set_ylabel("Prędkość [km/h]")
        ax.grid(alpha=0.3)
        ax.legend(loc="upper right")
        figure.tight_layout()

        canvas = FigureCanvasTkAgg(figure, master=window)
        NavigationToolbar2Tk(canvas, window)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        canvas.draw()