import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageDraw
from core.config import CONFIG, CONFIG_ERROR
from core.gpx_parser import parse_gpx_file
from core.track import Runner, SPEED_CLASSES, format_time, zone_labels
from ui.calibration import CalibrationWindow
from ui.charts import ChartStrip, show_chart_window
from ui.map_view import MapView
from ui.trim import TrimWindow

RUNNER_COLORS = CONFIG["runner_colors"]
FRAME_MS = 100
SIDE_PANEL_WIDTH = 270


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
        self.master.protocol("WM_DELETE_WINDOW", self.close)
        setup_style(master)

        self.original_image = None
        self.transform = None
        self.calibration = None
        self.trim_window = None
        self.follow_choices = []
        self.speed = 1
        self.is_paused = True
        self.runners = []
        self.elapsed = 0.0
        self.end = 0.0
        self._updating_timeline = False

        self._setup_ui()
        if CONFIG_ERROR:
            messagebox.showwarning("Konfiguracja", "Błąd w pliku konfiguracyjnym, użyto ustawień domyślnych:\n"
                                   + CONFIG_ERROR)
        self._animate()

    #interfejs

    def _setup_ui(self):
        toolbar = ttk.Frame(self.master, padding=(6, 6, 6, 0))
        toolbar.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(toolbar, text="Mapa / kalibracja", command=self.open_calibration).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="Wczytaj trasy", command=self.load_gpx).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(toolbar, text="Statystyki", command=self.show_stats).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="Eksport do PNG", command=self.export_png).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(toolbar, text="Wykres", command=self.show_chart).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(toolbar, text="Przytnij ślad", command=self.open_trim).pack(side=tk.LEFT, padx=(4, 0))

        vertical = ttk.PanedWindow(self.master, orient=tk.VERTICAL)
        vertical.pack(fill=tk.BOTH, expand=True)
        horizontal = ttk.PanedWindow(vertical, orient=tk.HORIZONTAL)
        vertical.add(horizontal, weight=1)

        self.map_view = MapView(horizontal, on_zoom=self._redraw, width=900, height=560)
        horizontal.add(self.map_view, weight=1)
        self.map_view.add_zoom_buttons(toolbar)
        self.follow = tk.BooleanVar(value=False)
        ttk.Checkbutton(toolbar, text="Śledź zawodnika", variable=self.follow, style="Toolbutton",
                        command=self.map_view.reset_follow).pack(side=tk.LEFT, padx=(8, 0))
        self.follow_combo = ttk.Combobox(toolbar, state="readonly", width=18)
        self.follow_combo.pack(side=tk.LEFT, padx=(4, 0))
        self.follow_combo.bind("<<ComboboxSelected>>", self._on_follow_choice)

        side = ttk.Frame(horizontal, width=SIDE_PANEL_WIDTH, padding=(6, 6, 6, 0))
        side.pack_propagate(False)
        horizontal.add(side, weight=0)
        runners_box = ttk.LabelFrame(side, text="Zawodnicy", padding=6)
        runners_box.pack(fill=tk.X)
        self.runner_list = tk.Listbox(runners_box, selectmode=tk.MULTIPLE, exportselection=False,
                                      height=10, activestyle="none", font=("Segoe UI", 10))
        self.runner_list.pack(fill=tk.X)
        self.runner_list.bind("<<ListboxSelect>>", lambda event: self._on_selection_change())
        ttk.Button(runners_box, text="Usuń zaznaczonych", command=self.remove_selected).pack(fill=tk.X, pady=(6, 0))

        self.legend_frame = ttk.LabelFrame(side, text="Legenda", padding=6)
        self.legend_frame.pack(fill=tk.X, pady=(10, 0))

        bottom = ttk.Frame(vertical)
        vertical.add(bottom, weight=0)
        playback = ttk.Frame(bottom, padding=6)
        playback.pack(side=tk.TOP, fill=tk.X)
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

        self.chart = ChartStrip(bottom)
        self.chart.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self._update_legend()

    def close(self):
        if self.calibration is not None and not self.calibration.confirm_unsaved():
            return
        self.master.destroy()

    #mapa i trasy

    def open_calibration(self):
        if self.calibration is None:
            self.calibration = CalibrationWindow(tk.Toplevel(self.master), on_done=self.set_map)
        else:
            self.calibration.master.deiconify()
            self.calibration.master.lift()

    def set_map(self, map_image, transform):
        self.transform = transform
        self.original_image = map_image

        self.runners = []
        self.runner_list.delete(0, tk.END)
        self.is_paused = True
        self.play_button.config(text="▶")
        self.map_view.set_image(map_image)
        self._on_runners_change()

    def _make_runner(self, path, color):
        points = [p for p in parse_gpx_file(path) if p["time"] is not None]
        if len(points) < 2:
            raise ValueError("za mało punktów ze znacznikiem czasu")
        name = os.path.splitext(os.path.basename(path))[0]
        return Runner(name, points, self.transform, color, path)

    def load_gpx(self):
        if self.transform is None:
            messagebox.showerror("Błąd", "Najpierw wczytaj i skalibruj mapę.")
            return

        gpx_files = filedialog.askopenfilenames(title="Wczytaj trasy", filetypes=[("Pliki GPX", "*.gpx"), ("Wszystkie pliki", "*.*")])
        if not gpx_files:
            return

        failed = []

        for gpx_file in gpx_files:
            try:
                runner = self._make_runner(gpx_file, self._next_color())
            except Exception:
                failed.append(os.path.basename(gpx_file))
                continue

            self.runners.append(runner)
            self.runner_list.insert(tk.END, runner.name)
            self.runner_list.itemconfig(tk.END, fg=runner.color, selectforeground=runner.color)
            self.runner_list.selection_set(tk.END)

        if failed:
            messagebox.showerror("Błąd", "Nie udało się wczytać tras (plik uszkodzony lub bez znaczników czasu):\n"
                                 + "\n".join(failed))
        self._on_runners_change()

    def replace_runner(self, old_runner, path):
        if old_runner not in self.runners:
            return
        i = self.runners.index(old_runner)
        try:
            runner = self._make_runner(path, old_runner.color)
        except Exception as error:
            messagebox.showerror("Błąd", f"Nie udało się wczytać przyciętego śladu:\n{error}")
            return
        self.runners[i] = runner
        self.runner_list.delete(i)
        self.runner_list.insert(i, runner.name)
        self.runner_list.itemconfig(i, fg=runner.color, selectforeground=runner.color)
        self.runner_list.selection_set(i)
        self._on_runners_change()
        messagebox.showinfo("Przycinanie śladu", f"Zapisano i wczytano przycięty ślad:\n{path}")

    def remove_selected(self):
        indices = self.runner_list.curselection()
        if not indices:
            messagebox.showinfo("Usuń zawodników", "Zaznacz na liście zawodników do usunięcia.")
            return
        for i in sorted(indices, reverse=True):
            self.runner_list.delete(i)
            del self.runners[i]
        self._on_runners_change()

    def _next_color(self):
        used = {r.color for r in self.runners}
        for color in RUNNER_COLORS:
            if color not in used:
                return color
        return RUNNER_COLORS[len(self.runners) % len(RUNNER_COLORS)]

    def _on_runners_change(self):
        self.end = max((r.duration for r in self.runners), default=0.0)
        self.elapsed = min(self.elapsed, self.end)
        self.timeline.configure(to=max(self.end, 1))
        self._sync_timeline()
        self._on_selection_change()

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

    def _followed_runner(self):
        i = self.follow_combo.current()
        return self.follow_choices[i] if 0 <= i < len(self.follow_choices) else None

    def _on_follow_choice(self, event):
        self.follow.set(True)
        self.map_view.reset_follow()

    def _update_follow_choices(self):
        current = self._followed_runner()
        self.follow_choices = self._selected_runners()
        self.follow_combo.configure(values=[r.name for r in self.follow_choices])
        if current in self.follow_choices:
            self.follow_combo.current(self.follow_choices.index(current))
        elif self.follow_choices:
            self.follow_combo.current(0)
            self.map_view.reset_follow()
        else:
            self.follow_combo.set("")

    def _on_selection_change(self):
        self._update_follow_choices()
        self._update_legend()
        self.chart.plot(self._selected_runners(), self.end)
        self._redraw()

    def _redraw(self):
        canvas = self.map_view.canvas
        canvas.delete("runner_path")
        selected = self._selected_runners()
        use_speed_colors = len(selected) == 1
        z = self.map_view.zoom_level
        followed = self._followed_runner() if self.follow.get() else None
        for runner in selected:
            lines, position = runner.segments(self.elapsed, use_speed_colors)
            for color, coords in lines:
                canvas.create_line([c * z for c in coords], fill=color, width=3, tags="runner_path")
            if position is not None:
                x, y = position[0] * z, position[1] * z
                r = 9 if runner is followed else 6
                canvas.create_oval(x - r, y - r, x + r, y + r, fill=runner.color,
                                   outline="black", width=2, tags="runner_path")
                if runner is followed:
                    self.map_view.follow(*position)
        self.chart.set_time(self.elapsed)
        if self.trim_window is not None and self.trim_window.window.winfo_exists():
            self.trim_window.set_time(self.elapsed)
        self.time_label.config(text=f"{format_time(self.elapsed)} / {format_time(self.end)}")

    def _update_legend(self):
        for widget in self.legend_frame.winfo_children():
            widget.destroy()

        selected = self._selected_runners()
        if len(selected) == 1:
            self.legend_frame.config(text="Legenda prędkości")
            rows = [(label, color) for label, (_, color, _) in zip(zone_labels(), SPEED_CLASSES)]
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

    #eksport, statystyki, wykres, przycinanie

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

        columns = (["Zawodnik", "Czas", "Dystans [km]", "Tempo [min/km]", "Prędkość [km/h]"]
                   + [f"{name} [%]" for _, _, name in SPEED_CLASSES] + ["Przerwy GPS"])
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

    def show_chart(self):
        selected = self._selected_runners()
        if not selected:
            messagebox.showinfo("Wykres", "Zaznacz zawodników na liście.")
            return
        show_chart_window(self.master, selected, self.chart.key(), self.end)

    def open_trim(self):
        selected = self._selected_runners()
        if len(selected) != 1:
            messagebox.showinfo("Przycinanie śladu", "Zaznacz na liście jednego zawodnika.")
            return
        if self.trim_window is not None and self.trim_window.window.winfo_exists():
            self.trim_window.window.destroy()
        self.trim_window = TrimWindow(self.master, selected[0], self.replace_runner)
        self.trim_window.set_time(self.elapsed)