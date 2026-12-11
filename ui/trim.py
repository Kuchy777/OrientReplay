import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from core.gpx_parser import trim_gpx_file
from core.track import format_time


class TrimWindow:
    def __init__(self, master, runner, on_saved):
        self.runner = runner
        self.on_saved = on_saved
        self.points = runner.processed_points
        self.start = 0
        self.end = len(self.points) - 1
        self.current = 0

        self.window = tk.Toplevel(master)
        self.window.title(f"Przycinanie śladu – {runner.name}")
        self.window.resizable(False, False)
        self.window.transient(master)

        frame = ttk.Frame(self.window, padding=12)
        frame.pack()
        ttk.Label(frame, text="Ustaw suwak czasu w oknie odtwarzacza na pierwszym lub ostatnim punkcie,\n"
                              "który ma pozostać w pliku, i kliknij odpowiedni przycisk.").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.point_label = ttk.Label(frame, font=("Consolas", 10))
        self.point_label.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))

        self.start_label = ttk.Label(frame)
        self.start_label.grid(row=2, column=0, sticky="w")
        ttk.Button(frame, text="Początek tutaj", command=self.set_start).grid(row=2, column=1, sticky="ew", pady=2)
        self.end_label = ttk.Label(frame)
        self.end_label.grid(row=3, column=0, sticky="w")
        ttk.Button(frame, text="Koniec tutaj", command=self.set_end).grid(row=3, column=1, sticky="ew", pady=2)
        ttk.Button(frame, text="Zapisz przycięty plik…", style="Accent.TButton",
                   command=self.save).grid(row=4, column=1, sticky="e", pady=(10, 0))
        self._refresh()

    def _point_text(self, index):
        return f"punkt {index + 1}, czas od startu {format_time(self.points[index]['t'])}"

    def _refresh(self):
        p = self.points[self.current]
        self.point_label.config(text=f"Bieżący punkt: {self.current + 1} z {len(self.points)}\n"
                                     f"Czas w pliku:  {p['time'].isoformat()}\n"
                                     f"Współrzędne:   {p['lat']}, {p['lon']}")
        self.start_label.config(text=f"Początek: {self._point_text(self.start)}")
        self.end_label.config(text=f"Koniec: {self._point_text(self.end)}")

    def set_time(self, elapsed):
        index = self.runner.index_at(elapsed)
        if index != self.current:
            self.current = index
            self._refresh()

    def set_start(self):
        self.start = self.current
        self._refresh()

    def set_end(self):
        self.end = self.current
        self._refresh()

    def save(self):
        if self.start >= self.end:
            messagebox.showerror("Błąd", "Początek musi być wcześniej niż koniec.", parent=self.window)
            return
        base = os.path.splitext(os.path.basename(self.runner.path))[0]
        path = filedialog.asksaveasfilename(
            parent=self.window,
            title="Zapisz przycięty ślad",
            initialdir=os.path.dirname(self.runner.path),
            initialfile=f"{base}_przyciety.gpx",
            defaultextension=".gpx",
            filetypes=[("Pliki GPX", "*.gpx")],
        )
        if not path:
            return
        try:
            trim_gpx_file(self.runner.path, path, self.points[self.start]["time"], self.points[self.end]["time"])
        except Exception as error:
            messagebox.showerror("Błąd", f"Nie udało się zapisać pliku:\n{error}", parent=self.window)
            return
        self.window.destroy()
        self.on_saved(self.runner, path)