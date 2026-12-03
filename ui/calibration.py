import json
import math
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
from core.map_loader import load_map
from core.transform import AffineTransform

MARKER_COLORS = ["red", "green", "blue"]
MARKER_HIT_RADIUS = 10


class CalibrationWindow:
    def __init__(self, master, on_done):
        self.master = master
        self.on_done = on_done
        self.master.title("Kalibracja mapy")
        self.master.geometry("1000x750")

        self.calibration_points = []
        self.transform = AffineTransform()

        self.original_image = None
        self.image_path = None
        self.zoom_level = 1.0

        self._setup_ui()
        self._bind_events()
        self._update_status()

    def _setup_ui(self):
        toolbar = ttk.Frame(self.master, padding=(6, 6, 6, 0))
        toolbar.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(toolbar, text="Wczytaj mapę", command=self.load_map).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="Wczytaj kalibrację", command=self.load_calibration).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(toolbar, text="Zapisz kalibrację", command=self.save_calibration).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(toolbar, text="Cofnij ostatni punkt", command=self.undo_point).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="Resetuj kalibrację", command=self.reset_calibration).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(toolbar, text="Zatwierdź kalibrację", style="Accent.TButton",
                   command=self.start_player).pack(side=tk.RIGHT)

        self.status_label = ttk.Label(self.master, padding=(8, 4))
        self.status_label.pack(side=tk.BOTTOM, fill=tk.X)

        self.scroll_x = ttk.Scrollbar(self.master, orient=tk.HORIZONTAL)
        self.scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        self.scroll_y = ttk.Scrollbar(self.master, orient=tk.VERTICAL)
        self.scroll_y.pack(side=tk.RIGHT, fill=tk.Y)

        self.canvas = tk.Canvas(self.master, bg="#e6e6e6", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=(6, 0), pady=6)
        self.scroll_x.config(command=self.canvas.xview)
        self.scroll_y.config(command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=self.scroll_x.set, yscrollcommand=self.scroll_y.set)

    def _bind_events(self):
        self.canvas.bind("<MouseWheel>", self._on_zoom)
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonPress-3>", self._on_right_click)

    def _update_status(self):
        n = len(self.calibration_points)
        if self.original_image is None:
            text = "Wczytaj mapę lub zapisaną kalibrację."
        elif n < 3:
            text = f"Punkty kalibracyjne: {n}/3 — kliknij prawym przyciskiem myszy na mapie, aby dodać punkt."
        else:
            text = "Punkty kalibracyjne: 3/3 — mapa skalibrowana. Prawy klik na znaczniku usuwa punkt."
        self.status_label.config(text=text)

    def _on_zoom(self, event):
        if self.original_image is None:
            return
        self.zoom_level *= 1.1 if event.delta > 0 else 0.9
        self.zoom_level = max(0.1, min(self.zoom_level, 5.0))
        new_size = (
            int(self.original_image.width * self.zoom_level),
            int(self.original_image.height * self.zoom_level),
        )
        resized_image = self.original_image.resize(new_size, Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(resized_image)
        self._show_image()

    def _show_image(self):
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self.photo)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._draw_markers()

    def _drag_start(self, event):
        self.canvas.scan_mark(event.x, event.y)

    def _drag_move(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _on_right_click(self, event):
        if self.original_image is None:
            return
        canvas_x = self.canvas.canvasx(event.x)
        canvas_y = self.canvas.canvasy(event.y)

        for idx, point in enumerate(self.calibration_points):
            distance = math.hypot(point["px"] * self.zoom_level - canvas_x, point["py"] * self.zoom_level - canvas_y)
            if distance <= MARKER_HIT_RADIUS:
                if messagebox.askyesno("Usuń punkt", f"Usunąć punkt kalibracyjny nr {idx + 1}?", parent=self.master):
                    self.calibration_points.pop(idx)
                    self._after_points_changed()
                return

        if len(self.calibration_points) >= 3:
            messagebox.showinfo("Informacja",
                                "Wprowadzono już 3 punkty kalibracyjne.\n"
                                "Aby zmienić punkt, kliknij prawym przyciskiem myszy na jego znaczniku i go usuń.",
                                parent=self.master)
            return

        self._show_gps_dialog(canvas_x / self.zoom_level, canvas_y / self.zoom_level)

    def _show_gps_dialog(self, real_x, real_y):
        dialog = tk.Toplevel(self.master)
        dialog.title("Współrzędne punktu kalibracyjnego")
        dialog.transient(self.master)
        dialog.resizable(False, False)

        frame = ttk.Frame(dialog, padding=12)
        frame.pack()
        ttk.Label(frame, text="Szerokość geograficzna:").grid(row=0, column=0, sticky="w", pady=2)
        lat_entry = ttk.Entry(frame, width=22)
        lat_entry.grid(row=0, column=1, pady=2)
        ttk.Label(frame, text="Długość geograficzna:").grid(row=1, column=0, sticky="w", pady=2)
        lon_entry = ttk.Entry(frame, width=22)
        lon_entry.grid(row=1, column=1, pady=2)

        def confirm(event=None):
            try:
                lat = float(lat_entry.get().replace(",", "."))
                lon = float(lon_entry.get().replace(",", "."))
            except ValueError:
                messagebox.showerror("Błąd", "Nieprawidłowe współrzędne. Wpisz liczby, np. 50.0412.", parent=dialog)
                return
            self.calibration_points.append({"px": real_x, "py": real_y, "lat": lat, "lon": lon})
            dialog.destroy()
            self._after_points_changed()

        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, columnspan=2, pady=(10, 0), sticky="e")
        ttk.Button(buttons, text="Anuluj", command=dialog.destroy).pack(side=tk.RIGHT)
        ttk.Button(buttons, text="Dodaj punkt", command=confirm).pack(side=tk.RIGHT, padx=(0, 4))

        dialog.bind("<Return>", confirm)
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        lat_entry.focus_set()
        dialog.grab_set()

    def _after_points_changed(self):
        self.transform = AffineTransform()
        if len(self.calibration_points) == 3:
            self._compute_transform()
        self._draw_markers()
        self._update_status()

    def _draw_markers(self):
        self.canvas.delete("marker")
        for idx, point in enumerate(self.calibration_points):
            color = MARKER_COLORS[idx % len(MARKER_COLORS)]
            cx = point["px"] * self.zoom_level
            cy = point["py"] * self.zoom_level
            self.canvas.create_oval(cx - 6, cy - 6, cx + 6, cy + 6, fill=color, outline="white", width=2, tags="marker")
            self.canvas.create_text(cx + 12, cy, text=str(idx + 1), fill=color, anchor="w",
                                    font=("Segoe UI", 11, "bold"), tags="marker")

    def undo_point(self):
        if self.calibration_points:
            self.calibration_points.pop()
            self._after_points_changed()

    def reset_calibration(self):
        if not self.calibration_points:
            return
        if messagebox.askyesno("Resetuj kalibrację", "Usunąć wszystkie punkty kalibracyjne?", parent=self.master):
            self.calibration_points = []
            self._after_points_changed()

    def save_calibration(self):
        if len(self.calibration_points) < 3:
            messagebox.showerror("Błąd", "Musisz wprowadzić 3 punkty kalibracyjne.", parent=self.master)
            return

        calibration_data = {
            "calibration_points": self.calibration_points,
            "transform_matrix": list(self.transform.matrix)[:6],
            "image_path": self.image_path
        }

        save_path = filedialog.asksaveasfilename(
            parent=self.master,
            title="Zapisz kalibrację",
            defaultextension=".json",
            filetypes=[("Pliki kalibracji (JSON)", "*.json"), ("Wszystkie pliki", "*.*")],
        )
        if save_path:
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(calibration_data, f, indent=4)
            messagebox.showinfo("Zapisano", f"Kalibracja zapisana w pliku:\n{save_path}", parent=self.master)

    def _compute_transform(self):
        pixels = [(p["px"], p["py"]) for p in self.calibration_points]
        gps = [(p["lat"], p["lon"]) for p in self.calibration_points]
        self.transform.fit(pixels, gps)

    def load_map_file(self, path):
        map_data = load_map(path)
        self.original_image = map_data["image"]
        self.image_path = path
        self.zoom_level = 1.0
        self.photo = ImageTk.PhotoImage(self.original_image)
        self._show_image()
        self._update_status()

    def load_calibration(self):
        load_path = filedialog.askopenfilename(
            parent=self.master,
            title="Wczytaj kalibrację",
            filetypes=[("Pliki kalibracji (JSON)", "*.json"), ("Wszystkie pliki", "*.*")]
        )
        if not load_path:
            return
        try:
            with open(load_path, "r", encoding="utf-8") as f:
                calibration_data = json.load(f)
            points = calibration_data["calibration_points"]
        except (OSError, ValueError, KeyError):
            messagebox.showerror("Błąd", "Nie udało się odczytać pliku kalibracji.", parent=self.master)
            return

        image_path = calibration_data.get("image_path") or ""
        candidates = [image_path, os.path.join(os.path.dirname(load_path), os.path.basename(image_path))]
        image_path = next((p for p in candidates if p and os.path.isfile(p)), None)

        if image_path:
            try:
                self.load_map_file(image_path)
            except (OSError, ValueError) as error:
                messagebox.showerror("Błąd", f"Nie udało się wczytać mapy:\n{error}", parent=self.master)
        elif self.original_image is None:
            messagebox.showwarning("Uwaga", "Nie znaleziono pliku mapy z kalibracji. Wskaż plik mapy.",
                                   parent=self.master)
            self.load_map()

        self.calibration_points = points
        self._after_points_changed()

    def load_map(self):
        map_file = filedialog.askopenfilename(
            parent=self.master,
            title="Wybierz plik mapy",
            filetypes=[("Obrazy (PNG, JPG)", "*.png *.jpg *.jpeg"), ("Wszystkie pliki", "*.*")]
        )
        if not map_file:
            return
        try:
            self.load_map_file(map_file)
        except (OSError, ValueError) as error:
            messagebox.showerror("Błąd", f"Nie udało się wczytać mapy:\n{error}", parent=self.master)

    def start_player(self):
        if self.original_image is None:
            messagebox.showerror("Błąd", "Najpierw wczytaj mapę.", parent=self.master)
            return
        if self.transform.matrix is None:
            messagebox.showerror("Błąd", "Mapa nie jest skalibrowana. Dodaj 3 punkty lub wczytaj kalibrację z pliku.",
                                 parent=self.master)
            return
        self.on_done(self.original_image, self.transform)
        self.master.destroy()