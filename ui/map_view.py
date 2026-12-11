import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk

MIN_ZOOM = 0.1
MAX_ZOOM = 5.0
MAX_PIXELS = 60_000_000  
ZOOM_STEP = 1.25


class MapView(ttk.Frame):
    def __init__(self, master, on_zoom=None, **canvas_options):
        super().__init__(master, padding=(6, 6, 6, 0))
        self.on_zoom = on_zoom
        self.image = None
        self.photo = None
        self.zoom_level = 1.0
        self._follow_last = None

        scroll_x = ttk.Scrollbar(self, orient=tk.HORIZONTAL)
        scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        scroll_y = ttk.Scrollbar(self, orient=tk.VERTICAL)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas = tk.Canvas(self, bg="#e6e6e6", highlightthickness=0, **canvas_options)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_x.config(command=self.canvas.xview)
        scroll_y.config(command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=scroll_x.set, yscrollcommand=scroll_y.set)
        self.image_id = self.canvas.create_image(0, 0, anchor=tk.NW)

        self.canvas.bind("<MouseWheel>", lambda e: self.zoom(1.1 if e.delta > 0 else 1 / 1.1, e.x, e.y))
        self.canvas.bind("<ButtonPress-1>", lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind("<B1-Motion>", lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))

    def add_zoom_buttons(self, toolbar):
        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(toolbar, text="+", width=3, command=lambda: self.zoom(ZOOM_STEP)).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="−", width=3, command=lambda: self.zoom(1 / ZOOM_STEP)).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(toolbar, text="Cała mapa", command=self.fit).pack(side=tk.LEFT, padx=(4, 0))

    def set_image(self, image):
        self.image = image
        self._follow_last = None
        self.fit()

    def fit(self):
        if self.image is None:
            return
        self.update_idletasks()
        scale = min(self.canvas.winfo_width() / self.image.width, self.canvas.winfo_height() / self.image.height)
        self._render(min(scale, 1.0))
        self._scroll_to(0, 0)

    def zoom(self, factor, x=None, y=None):
        if self.image is None:
            return
        if x is None:
            x, y = self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2
       
        image_x = self.canvas.canvasx(x) / self.zoom_level
        image_y = self.canvas.canvasy(y) / self.zoom_level
        self._render(self.zoom_level * factor)
        self._scroll_to(image_x * self.zoom_level - x, image_y * self.zoom_level - y)

    def _render(self, zoom_level):
        max_zoom = min(MAX_ZOOM, (MAX_PIXELS / (self.image.width * self.image.height)) ** 0.5)
        self.zoom_level = max(MIN_ZOOM, min(zoom_level, max_zoom))
        size = (round(self.image.width * self.zoom_level), round(self.image.height * self.zoom_level))
        self.photo = ImageTk.PhotoImage(self.image.resize(size, Image.Resampling.LANCZOS))
        self.canvas.itemconfig(self.image_id, image=self.photo)
        self.canvas.configure(scrollregion=(0, 0, *size))
        if self.on_zoom:
            self.on_zoom()

    def _scroll_to(self, left, top):
        self.canvas.xview_moveto(left / self.photo.width())
        self.canvas.yview_moveto(top / self.photo.height())

    def reset_follow(self):
        self._follow_last = None

    def follow(self, x, y):
        if (x, y) == self._follow_last:
            return
        z = self.zoom_level
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        left, top = self.canvas.canvasx(0), self.canvas.canvasy(0)
        if not (0 <= x * z - left <= width and 0 <= y * z - top <= height):
            self._scroll_to(x * z - width / 2, y * z - height / 2)
        elif self._follow_last is not None:
            last_x, last_y = self._follow_last
            self._scroll_to(left + (x - last_x) * z, top + (y - last_y) * z)
        self._follow_last = (x, y)