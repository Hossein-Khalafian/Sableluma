"""Sableluma desktop window.

The shell stays in place: scopes on the left, the frame in the centre,
the reading on the right. Only the centre moves.
"""

import os
import tempfile
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox

import numpy as np

try:
    import light
except Exception:
    import traceback

    light = None
    _LIGHT_ERROR = traceback.format_exc()
else:
    _LIGHT_ERROR = ""

LIGHT = {
    "bg": "#E6EAF3",
    "side": "#D5DCEB",
    "stage": "#C9D1E3",
    "card": "#F7F8FB",
    "ink": "#1C2433",
    "muted": "#4E5A73",
    "line": "#B7C1D4",
    "button": "#5A6A97",
    "button_ink": "#FFFFFF",
    "sheen": "#8E9BB8",
    "status": "#D9E0EE",
    "mat": (28, 36, 52),
    "track": "#C5CEDF",
}
DARK = {
    "bg": "#1A2233",
    "side": "#243044",
    "stage": "#121826",
    "card": "#2C3A52",
    "ink": "#F3F6FB",
    "muted": "#C5CEDF",
    "line": "#3E4C66",
    "button": "#5A6A97",
    "button_ink": "#F4F7FC",
    "sheen": "#A8B4D0",
    "status": "#151C2A",
    "mat": (18, 24, 36),
    "track": "#334158",
}
IMAGE_TYPES = [
    ("Frames", "*.png *.jpg *.jpeg *.webp *.tif *.tiff *.bmp"),
    ("All files", "*.*"),
]


def face(root):
    names = set(tkfont.families(root))
    for name in ("Segoe UI", "DejaVu Sans", "Arial", "Tahoma"):
        if name in names:
            return name
    return "TkDefaultFont"


def relaunch_without_console():
    """Hide a console without leaving this process.

    Starting a second hidden process and then exiting made the window
    vanish when that second process died, and left no message.
    """
    if os.name != "nt":
        return
    try:
        import ctypes

        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def report_start_failure(text, root=None):
    import traceback

    if not text:
        text = traceback.format_exc()
    try:
        Path(__file__).resolve().parent.joinpath("lightdna-error.log").write_text(text, encoding="utf-8")
    except Exception:
        pass
    try:
        owns = root is None
        if owns:
            root = tk.Tk()
            root.withdraw()
        messagebox.showerror("Sableluma", "The window could not open.\n\n" + text[-1500:], parent=root)
        if owns:
            root.destroy()
    except Exception:
        pass


def fill_screen(root):
    root.update_idletasks()
    width = root.winfo_screenwidth()
    height = root.winfo_screenheight()
    try:
        root.state("zoomed")
    except tk.TclError:
        root.geometry("%sx%s+0+0" % (width, height))

    def cover():
        if root.winfo_width() < int(width * 0.85) or root.winfo_height() < int(height * 0.75):
            root.geometry("%sx%s+0+0" % (width, height))

    root.after(80, cover)


def fit_rgb(rgb, max_w, max_h):
    height, width = rgb.shape[:2]
    scale = min(max_w / float(max(width, 1)), max_h / float(max(height, 1)), 1.0)
    new_w = max(1, int(round(width * scale)))
    new_h = max(1, int(round(height * scale)))
    if light is not None and hasattr(light, "resample_rgb"):
        try:
            return light.resample_rgb(rgb, new_h, new_w)
        except Exception:
            pass
    rows = np.linspace(0, max(height, 1) - 1, new_h).astype(np.int32)
    cols = np.linspace(0, max(width, 1) - 1, new_w).astype(np.int32)
    return np.ascontiguousarray(np.asarray(rgb)[rows][:, cols])


_photo_serial = 0


def photo_from_rgb(rgb):
    """Write a real PNG. Each view gets its own file so the window cannot reuse an old picture."""
    global _photo_serial
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    folder = Path(tempfile.gettempdir()) / "lightdna-view"
    folder.mkdir(exist_ok=True)
    _photo_serial += 1
    path = folder / ("view-%s.png" % _photo_serial)
    path.write_bytes(light._png_bytes(rgb))
    photo = tk.PhotoImage(file=str(path))
    if _photo_serial > 16:
        stale = folder / ("view-%s.png" % (_photo_serial - 16))
        try:
            stale.unlink()
        except OSError:
            pass
    return photo


class App:
    def __init__(self, root):
        self.root = root
        self.font_name = face(root)
        self.dark = True
        self.step = "frame"
        self.sliding = False
        self.slide_token = 0
        self.play_token = 0
        self.reference_key = "north"
        self.frame_a = None
        self.frame_b = None
        self.fixed = None
        self.info_a = None
        self.info_b = None
        self.info_fixed = None
        self.fixes = []
        self.graded = None
        self.luts = None
        self.full_fixed = None
        self.fast_original = None
        self.fast_fixed = None
        self.strength_value = 100
        self.strength_job = None
        self.full_layer = None
        self.full_source = "grade"
        self.full_buttons = []
        self.full_icon = None
        self.path_a = ""
        self.path_b = ""
        self.photos = {}
        self.styled = []
        self.resize_job = None
        root.title("Sableluma")
        root.minsize(1100, 700)
        self._build()
        root.bind("<Configure>", self._resized)
        fill_screen(root)
        self.show_step("frame", animate=False)
        self.set_status("Open a frame.")
        try:
            self._open_with_logo()
        except Exception:
            pass

    def colors(self):
        return DARK if self.dark else LIGHT

    def _style(self, widget, role):
        self.styled.append((widget, role))
        self._paint(widget, role)
        return widget

    def _paint(self, widget, role):
        colors = self.colors()
        if role == "button":
            widget.configure(bg=colors["button"], fg=colors["button_ink"], activebackground=colors["sheen"], activeforeground=colors["ink"])
            return
        if role == "side":
            widget.configure(bg=colors["side"])
            return
        if role == "stage":
            widget.configure(bg=colors["stage"])
            return
        if role == "card":
            try:
                widget.configure(bg=colors["card"], highlightbackground=colors["line"], highlightthickness=1)
            except tk.TclError:
                widget.configure(bg=colors["card"])
            return
        if role == "sheen":
            widget.configure(bg=colors["sheen"])
            return
        if role == "muted":
            widget.configure(bg=self._parent_bg(widget), fg=colors["muted"])
            return
        if role == "ink":
            widget.configure(bg=self._parent_bg(widget), fg=colors["ink"])
            return
        if role == "status":
            widget.configure(bg=colors["status"], fg=colors["muted"])
            return
        widget.configure(bg=colors["bg"])

    def _parent_bg(self, widget):
        try:
            return widget.master.cget("bg")
        except tk.TclError:
            return self.colors()["bg"]

    def apply_theme(self):
        self.root.configure(bg=self.colors()["bg"])
        alive = []
        for widget, role in self.styled:
            try:
                if not int(widget.winfo_exists()):
                    continue
            except tk.TclError:
                continue
            alive.append((widget, role))
            self._paint(widget, role)
        self.styled = alive
        self.theme_button.configure(text="Light" if self.dark else "Dark")
        self._draw_full_icon()
        for button in list(self.full_buttons):
            try:
                if not int(button.winfo_exists()):
                    continue
                button.configure(image=self.full_icon, bg=self.colors()["stage"], activebackground=self.colors()["stage"])
            except tk.TclError:
                continue
        self._mark_step()
        self._mark_ref()
        self._fill()

    def toggle_theme(self):
        self.dark = not self.dark
        self.apply_theme()

    def _build(self):
        root = self.root
        self._style(root, "bg")
        header = self._style(tk.Frame(root), "bg")
        header.pack(fill="x", padx=22, pady=(14, 8))
        self.logo_photo = self._load_logo()
        if self.logo_photo is not None:
            logo_label = tk.Label(header, image=self.logo_photo, bd=0, highlightthickness=0)
            self._style(logo_label, "bg")
            logo_label.pack(side="left", padx=(0, 10))
        self._style(tk.Label(header, text="Sableluma", font=(self.font_name, 22, "bold")), "ink").pack(side="left")
        self.theme_button = self._style(
            tk.Button(header, text="Light", command=self.toggle_theme, relief="flat", bd=0, padx=14, pady=6, cursor="hand2", font=(self.font_name, 11, "bold")),
            "button",
        )
        self.theme_button.pack(side="right")
        self.about_button = self._style(
            tk.Button(header, text="About", command=lambda: self.show_step("about"), relief="flat", bd=0, padx=14, pady=6, cursor="hand2", font=(self.font_name, 11, "bold")),
            "button",
        )
        self.about_button.pack(side="right", padx=(0, 8))

        self.status = self._style(tk.Label(root, text="", anchor="w", font=(self.font_name, 11), padx=16, pady=8), "status")
        self.status.pack(fill="x", side="bottom")

        body = self._style(tk.Frame(root), "bg")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        left = self._style(tk.Frame(body, width=230), "side")
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self._style(tk.Label(left, text="Steps", anchor="w", font=(self.font_name, 11, "bold")), "muted").pack(fill="x", padx=14, pady=(14, 8))
        self.step_buttons = {}
        for key, label in (("frame", "1   Frame"), ("repair", "2   Repair"), ("compare", "3   Match")):
            button = tk.Button(left, text=label, command=lambda name=key: self.show_step(name), anchor="w", relief="flat", bd=0, padx=12, pady=8, cursor="hand2", font=(self.font_name, 12))
            self._style(button, "side")
            button.pack(fill="x", padx=10, pady=2)
            self.step_buttons[key] = button
        self._style(tk.Label(left, text="Histogram", anchor="w", font=(self.font_name, 11, "bold")), "muted").pack(fill="x", padx=14, pady=(18, 6))
        self.histogram = tk.Canvas(left, height=120, highlightthickness=0)
        self.styled.append((self.histogram, "side"))
        self.histogram.pack(fill="x", padx=14, pady=(0, 14))

        right = self._style(tk.Frame(body, width=300), "side")
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        self._style(tk.Label(right, text="Reading", anchor="w", font=(self.font_name, 11, "bold")), "muted").pack(fill="x", padx=14, pady=(14, 8))
        self.reading = self._style(tk.Label(right, text="", justify="left", anchor="nw", font=(self.font_name, 12)), "ink")
        self.reading.pack(fill="x", padx=14)
        self.meters = tk.Canvas(right, height=92, highlightthickness=0)
        self.styled.append((self.meters, "side"))
        self.meters.pack(fill="x", padx=14, pady=(8, 4))
        self._style(tk.Label(right, text="Palette", anchor="w", font=(self.font_name, 11, "bold")), "muted").pack(fill="x", padx=14, pady=(10, 4))
        self.palette = tk.Canvas(right, height=56, highlightthickness=0)
        self.styled.append((self.palette, "side"))
        self.palette.pack(fill="x", padx=14)
        self._style(tk.Label(right, text="Light reference", anchor="w", font=(self.font_name, 11, "bold")), "muted").pack(fill="x", padx=14, pady=(12, 4))
        self.ref_buttons = {}
        for key, label in (("north", "North light 6500 K"), ("daylight", "Daylight 5600 K"), ("tungsten", "Tungsten 3200 K"), ("frame", "Use frame B")):
            button = tk.Button(right, text=label, command=lambda name=key: self.choose_reference(name), anchor="w", relief="flat", bd=0, padx=10, pady=5, cursor="hand2", font=(self.font_name, 10))
            self._style(button, "side")
            button.pack(fill="x", padx=14, pady=1)
            self.ref_buttons[key] = button
        self.strength_scale = tk.Scale(
            right,
            from_=0,
            to=100,
            orient="horizontal",
            label="Strength",
            resolution=1,
            command=self._strength_moved,
            highlightthickness=0,
            bd=0,
            sliderlength=18,
        )
        self.styled.append((self.strength_scale, "side"))
        self.actions = self._style(tk.Frame(right), "side")
        self.actions.pack(fill="x", padx=14, pady=(16, 8))

        self.full_buttons = []
        self._draw_full_icon()
        self.stage = self._style(tk.Frame(body), "stage")
        self.stage.pack(side="left", fill="both", expand=True, padx=12)
        self.glass = self._style(tk.Frame(self.stage, width=12), "sheen")
        self.veil = tk.Label(self.stage, bd=0, highlightthickness=0)
        self.views = {}
        for name in ("frame", "repair", "compare", "about"):
            self.views[name] = self._style(tk.Frame(self.stage), "stage")
        self._build_frame()
        self._build_repair()
        self._build_compare()
        self._build_about()
        self._sync_actions()
        self._mark_ref()

    def _button(self, parent, text, command):
        button = tk.Button(parent, text=text, command=command, relief="flat", bd=0, padx=14, pady=8, cursor="hand2", font=(self.font_name, 11, "bold"))
        return self._style(button, "button")

    def _hex_rgb(self, text):
        return tuple(int(text[index:index + 2], 16) for index in (1, 3, 5))

    def _draw_full_icon(self):
        size = 28
        plate = np.empty((size, size, 3), dtype=np.uint8)
        plate[:] = self._hex_rgb(self.colors()["stage"])
        ink = self._hex_rgb(self.colors()["ink"])

        def bar(y0, x0, y1, x1):
            plate[y0:y1, x0:x1] = ink

        bar(4, 4, 6, 12)
        bar(4, 4, 12, 6)
        bar(4, 16, 6, 24)
        bar(4, 22, 12, 24)
        bar(22, 4, 24, 12)
        bar(16, 4, 24, 6)
        bar(22, 16, 24, 24)
        bar(16, 22, 24, 24)
        self.full_icon = photo_from_rgb(plate)

    def _icon_button(self, parent, source):
        button = tk.Button(
            parent,
            image=self.full_icon,
            command=lambda name=source: self.show_full(name),
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=2,
            pady=2,
        )
        self._style(button, "stage")
        button.configure(activebackground=self.colors()["stage"])
        button.bind("<Enter>", lambda _event: self.set_status("Full picture."))
        self.full_buttons.append(button)
        return button

    def _column(self, parent, title, source):
        column = self._style(tk.Frame(parent), "stage")
        self._style(tk.Label(column, text=title, font=(self.font_name, 12, "bold")), "ink").pack(side="top")
        self._icon_button(column, source).pack(side="bottom", pady=(6, 4))
        picture = self._style(tk.Label(column), "stage")
        picture.pack(side="top", fill="both", expand=True)
        return column, picture

    def _build_frame(self):
        page = self.views["frame"]
        self.frame_holder = self._style(tk.Frame(page), "stage")
        self._icon_button(self.frame_holder, "a").pack(side="bottom", pady=(6, 4))
        self.frame_image = self._style(tk.Label(self.frame_holder), "stage")
        self.frame_image.pack(side="top", fill="both", expand=True)
        self.frame_empty = self._style(tk.Frame(page), "card")
        self._style(tk.Label(self.frame_empty, text="Open a frame", font=(self.font_name, 22, "bold")), "ink").pack(pady=(36, 8))
        self._style(tk.Label(self.frame_empty, text="The picture stays in the centre.", font=(self.font_name, 12)), "muted").pack()
        self._button(self.frame_empty, "Open frame", self.open_frame).pack(pady=22)

    def _build_repair(self):
        page = self.views["repair"]
        pictures = self._style(tk.Frame(page), "stage")
        pictures.pack(fill="both", expand=True, padx=18, pady=12)
        left, self.before_image = self._column(pictures, "Before", "a")
        right, self.after_image = self._column(pictures, "After", "grade")
        left.pack(side="left", fill="both", expand=True)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))

    def _build_compare(self):
        page = self.views["compare"]
        foot = self._style(tk.Frame(page), "stage")
        foot.pack(side="bottom", fill="x", padx=18, pady=(0, 10))
        self._style(tk.Label(foot, text="Color table", anchor="w", font=(self.font_name, 11, "bold")), "muted").pack(fill="x")
        self.table = tk.Canvas(foot, height=44, highlightthickness=0, bd=0)
        self.styled.append((self.table, "stage"))
        self.table.pack(fill="x", pady=(4, 6))
        self.compare_note = self._style(tk.Label(foot, text="", justify="left", anchor="w", font=(self.font_name, 12)), "ink")
        self.compare_note.pack(fill="x")
        pictures = self._style(tk.Frame(page), "stage")
        pictures.pack(fill="both", expand=True, padx=18, pady=12)
        left, self.compare_a = self._column(pictures, "Your frame", "grade")
        right, self.compare_b = self._column(pictures, "Reference", "b")
        left.pack(side="left", fill="both", expand=True)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))

    def _write_logo(self, path):
        import math
        import struct
        import zlib

        size = 512
        picture = np.zeros((size, size, 4), dtype=np.float32)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        center = (size - 1) / 2.0
        dist = np.sqrt((xx - center) ** 2 + (yy - center) ** 2)

        def paint_disc(radius, color, soft=2.0):
            cover = np.clip((radius - dist) / soft, 0.0, 1.0)[:, :, None]
            src = np.array(color, dtype=np.float32)
            picture[:] = picture * (1.0 - cover) + src * cover

        paint_disc(168, (90, 106, 151, 255))
        paint_disc(112, (58, 70, 108, 255), 1.6)

        def paint_dot(x, y, radius, color):
            y0, y1 = max(0, int(y - radius - 3)), min(size, int(y + radius + 4))
            x0, x1 = max(0, int(x - radius - 3)), min(size, int(x + radius + 4))
            patch_y, patch_x = np.ogrid[y0:y1, x0:x1]
            cover = np.clip((radius - np.sqrt((patch_x - x) ** 2 + (patch_y - y) ** 2)) / 1.35, 0.0, 1.0)[:, :, None]
            src = np.array(color, dtype=np.float32)
            picture[y0:y1, x0:x1] = picture[y0:y1, x0:x1] * (1.0 - cover) + src * cover

        for index in range(160):
            amount = index / 159.0
            y = 78 + amount * 356
            wave = math.sin(amount * math.pi * 3.15)
            x1 = center + wave * 92
            x2 = center - wave * 92
            if index % 8 == 0:
                left, right = sorted((int(x1), int(x2)))
                row = int(y)
                picture[row - 1:row + 2, left:right] = (214, 222, 234, 220)
            bead = 8.0 if index % 8 == 0 else 3.4
            paint_dot(x1, y, bead, (244, 247, 252, 255))
            paint_dot(x2, y, bead, (186, 198, 222, 255))
        paint_dot(center, center, 12, (244, 247, 252, 255))
        self.logo_rgba = np.clip(picture, 0, 255).astype(np.uint8)
        alpha = self.logo_rgba[:, :, 3:4].astype(np.float32) / 255.0
        plate = np.array((26, 34, 51), dtype=np.float32)
        self.logo_rgb = np.clip(self.logo_rgba[:, :, :3] * alpha + (1.0 - alpha) * plate, 0, 255).astype(np.uint8)
        raw = b"".join(b"\x00" + self.logo_rgba[row].tobytes() for row in range(size))

        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))

    def _load_logo(self):
        path = Path(__file__).resolve().parent / "logo.png"
        if path.is_file():
            try:
                from PIL import Image

                image = Image.open(path).convert("RGBA")
                arr = np.asarray(image, dtype=np.float32)
                alpha = arr[:, :, 3:4] / 255.0
                plate = np.array((26, 34, 51), dtype=np.float32)
                self.logo_rgb = np.clip(arr[:, :, :3] * alpha + (1.0 - alpha) * plate, 0, 255).astype(np.uint8)
            except Exception:
                self.logo_rgb = None
        else:
            try:
                self._write_logo(path)
            except Exception:
                self.logo_rgb = None
        if not path.is_file():
            return None
        try:
            photo = tk.PhotoImage(file=str(path))
        except tk.TclError:
            return None
        factor = max(1, photo.width() // 36)
        if factor > 1:
            photo = photo.subsample(factor, factor)
        return photo

    def _build_about(self):
        page = self.views["about"]
        card = self._style(tk.Frame(page), "card")
        card.place(relx=0.5, rely=0.5, anchor="center", width=560, height=420)
        self._style(tk.Frame(card, height=4), "sheen").pack(fill="x")
        if self.logo_photo is not None:
            mark = tk.Label(card, image=self.logo_photo, bd=0, highlightthickness=0)
            self._style(mark, "card")
            mark.pack(pady=(18, 4))
        self._style(tk.Label(card, text="Sableluma", font=(self.font_name, 24, "bold")), "ink").pack()
        self._style(tk.Label(card, text="Hossein Khalafian", font=(self.font_name, 14, "bold")), "ink").pack(pady=(12, 0))
        self._style(tk.Label(card, text="Student at TUMO Labs, Yerevan", font=(self.font_name, 12)), "muted").pack(pady=(4, 10))
        self._style(
            tk.Label(
                card,
                text="This tool reads the light in a film frame and can aim that light at a reference. The numbers are estimates. They do not judge the photograph.",
                justify="center",
                wraplength=480,
                font=(self.font_name, 12),
            ),
            "muted",
        ).pack(padx=24)

    def _sync_actions(self):
        for child in self.actions.winfo_children():
            child.destroy()
        if self.step == "repair":
            self._button(self.actions, "Change frame", self.open_frame).pack(fill="x")
            self._button(self.actions, "Save image", self.save_image).pack(fill="x", pady=(8, 0))
        elif self.step == "compare":
            self._button(self.actions, "Change frame", self.open_frame).pack(fill="x")
            self._button(self.actions, "Open reference", self.open_second).pack(fill="x", pady=(8, 0))
            self._button(self.actions, "Apply table", self.apply_table).pack(fill="x", pady=(8, 0))
            self._button(self.actions, "Save report", self.save_report).pack(fill="x", pady=(8, 0))
        elif self.step == "about":
            self._button(self.actions, "Back", lambda: self.show_step("frame")).pack(fill="x")
        else:
            label = "Change frame" if self.frame_a is not None else "Open frame"
            self._button(self.actions, label, self.open_frame).pack(fill="x")
            self._button(self.actions, "Repair light", self.open_repair).pack(fill="x", pady=(8, 0))
        self._show_strength(self.full_fixed is not None and self.step in ("repair", "compare"))

    def set_status(self, text):
        self.status.configure(text="  " + text)

    def _show_strength(self, show):
        colors = self.colors()
        self.strength_scale.configure(
            bg=colors["side"],
            fg=colors["ink"],
            troughcolor=colors["track"],
            activebackground=colors["button"],
            highlightthickness=0,
        )
        if show:
            if not self.strength_scale.winfo_ismapped():
                self.strength_scale.pack(fill="x", padx=14, pady=(8, 0), before=self.actions)
            if int(self.strength_scale.get()) != self.strength_value:
                self.strength_scale.set(self.strength_value)
            return
        if self.strength_scale.winfo_ismapped():
            self.strength_scale.pack_forget()

    def _strength_moved(self, value):
        try:
            self.strength_value = int(round(float(value)))
        except (TypeError, ValueError):
            return
        if self.fast_fixed is None or self.frame_a is None:
            return
        if self.strength_job is not None:
            self.root.after_cancel(self.strength_job)
        self._preview_strength()
        self.strength_job = self.root.after(90, self._store_strength)

    def _preview_strength(self):
        if self.fast_original is None or self.fast_fixed is None:
            return
        mixed = light.blend_rgb(self.fast_original, self.fast_fixed, self.strength_value / 100.0)
        self.info_fixed = light.analyze(mixed)
        if self.step == "repair":
            self._show(self.after_image, mixed, "after", self._pair_box())
        elif self.step == "compare":
            self._show(self.compare_a, mixed, "compare-a", self._pair_box())
        self._draw_meters()
        self._draw_palette()
        if self.full_layer is not None and self.full_source == "grade":
            self._paint_full()

    def _store_strength(self):
        self.strength_job = None
        blended = self._blended()
        if blended is None:
            return
        self.fixed = blended
        if self.step == "compare":
            self.graded = blended

    def _fast(self, rgb):
        height, width = rgb.shape[:2]
        longest = max(height, width)
        if longest <= 1100:
            return rgb
        scale = 1100.0 / float(longest)
        return light.resample_rgb(rgb, max(1, int(round(height * scale))), max(1, int(round(width * scale))))

    def _remember_grade(self, graded):
        self.full_fixed = graded
        self.fast_original = self._fast(self.frame_a)
        self.fast_fixed = self._fast(graded)
        self.fixed = graded
        self.strength_value = 100

    def _blended(self):
        if self.frame_a is None:
            return None
        if self.full_fixed is None:
            return self.frame_a
        return light.blend_rgb(self.frame_a, self.full_fixed, self.strength_value / 100.0)

    def _picture(self, name):
        if name == "a":
            return self.frame_a
        if name == "b":
            return self.frame_b
        if name == "grade":
            return self._blended()
        return None

    def show_full(self, source="grade"):
        rgb = self._picture(source)
        if rgb is None:
            self.set_status("Open a frame first.")
            return
        self.full_source = source
        if self.full_layer is not None:
            self._paint_full()
            return
        layer = tk.Frame(self.root, bg="#000000")
        layer.place(x=0, y=0, relwidth=1, relheight=1)
        layer.lift()
        picture = tk.Label(layer, bg="#000000", bd=0)
        picture.pack(fill="both", expand=True)
        close = tk.Button(layer, text="Close", command=self.hide_full, relief="flat", bd=0, padx=16, pady=8, cursor="hand2", font=(self.font_name, 11, "bold"))
        self._style(close, "button")
        close.place(relx=1, rely=0, anchor="ne", x=-18, y=18)
        self.full_layer = layer
        self.full_picture = picture
        self.root.bind("<Escape>", self.hide_full)
        self._paint_full()

    def hide_full(self, _event=None):
        if self.full_layer is None:
            return
        self.full_layer.destroy()
        self.full_layer = None
        self.full_picture = None
        self.root.unbind("<Escape>")

    def _paint_full(self):
        rgb = self._picture(self.full_source)
        if rgb is None or self.full_layer is None:
            return
        self.root.update_idletasks()
        width = max(self.root.winfo_width() - 24, 640)
        height = max(self.root.winfo_height() - 24, 480)
        self.photos["full"] = photo_from_rgb(fit_rgb(rgb, width, height))
        self.full_picture.configure(image=self.photos["full"])

    def _resized(self, event):
        if event.widget is not self.root or self.sliding:
            return
        if self.resize_job is not None:
            self.root.after_cancel(self.resize_job)
        self.resize_job = self.root.after(120, self._fill)

    def show_step(self, name, animate=True):
        if name == "repair" and self.frame_a is None:
            self.set_status("Open a frame first.")
            return
        if name == "compare" and self.frame_a is None:
            self.set_status("Open a frame first.")
            return
        if name == "repair" and self.fixed is None and self.frame_a is not None:
            self.open_repair()
            return
        new = self.views[name]
        old_name = self.step
        old = self.views.get(old_name)
        changing = animate and old_name != name
        old_rgb = self._view_rgb(old_name) if changing else None
        if old_rgb is not None:
            self._cover(old_rgb)
            self.root.update()
        self.step = name
        self._mark_step()
        self._sync_actions()
        self._fill()
        if old is not None and old is not new:
            old.place_forget()
        self.glass.place_forget()
        new.place(x=0, y=0, relwidth=1, relheight=1)
        if old_rgb is not None:
            self.veil.lift()
        else:
            new.lift()
        new_rgb = self._view_rgb(name) if changing else None
        if old_rgb is not None and new_rgb is not None:
            self._play_glass(old_rgb, new_rgb)
            return
        self.veil.place_forget()

    def _mark_step(self):
        colors = self.colors()
        for key, button in self.step_buttons.items():
            if key == self.step:
                button.configure(bg=colors["button"], fg=colors["button_ink"])
            else:
                button.configure(bg=colors["side"], fg=colors["ink"])

    def _mark_ref(self):
        colors = self.colors()
        for key, button in self.ref_buttons.items():
            if key == self.reference_key:
                button.configure(bg=colors["button"], fg=colors["button_ink"])
            else:
                button.configure(bg=colors["side"], fg=colors["ink"])

    def choose_reference(self, key):
        if key == "frame" and self.info_b is None:
            self.set_status("Open a second frame before using it as the light.")
            self.show_step("compare", animate=True)
            return
        self.reference_key = key
        self._mark_ref()
        if self.frame_a is not None:
            self.open_repair()

    def _fill(self):
        self.resize_job = None
        self._draw_meters()
        self._draw_histogram()
        self._draw_palette()
        if self.step == "frame":
            self._fill_frame()
        elif self.step == "repair":
            self._fill_repair()
        elif self.step == "compare":
            self._fill_compare()

    def _board(self, rgb, size):
        fitted = fit_rgb(rgb, max(1, size[0] - 8), max(1, size[1] - 8))
        board = np.empty((size[1], size[0], 3), dtype=np.uint8)
        board[:] = self.colors()["mat"]
        y = max(0, (size[1] - fitted.shape[0]) // 2)
        x = max(0, (size[0] - fitted.shape[1]) // 2)
        board[y:y + fitted.shape[0], x:x + fitted.shape[1]] = fitted
        return board

    def _show(self, label, rgb, slot, size):
        photo = photo_from_rgb(self._board(rgb, size))
        self.photos[slot] = photo
        label.configure(image=photo)

    def _fill_frame(self):
        if self.frame_a is None:
            self.frame_holder.pack_forget()
            self.frame_empty.place(relx=0.5, rely=0.5, anchor="center", width=460, height=220)
            return
        self.frame_empty.place_forget()
        self.frame_holder.pack(fill="both", expand=True, padx=18, pady=(18, 8))
        self._show(self.frame_image, self.frame_a, "frame", self._stage_box())

    def _stage_box(self):
        self.root.update_idletasks()
        width = self.frame_image.winfo_width()
        height = self.frame_image.winfo_height()
        if width < 80 or height < 80:
            width = max(self.stage.winfo_width() - 36, 640)
            height = max(self.stage.winfo_height() - 36, 380)
        return width, height

    def _fill_repair(self):
        if self.frame_a is None or self.fixed is None:
            return
        size = self._pair_box()
        self._show(self.before_image, self.frame_a, "before", size)
        self._show(self.after_image, self.fixed, "after", size)

    def _fill_compare(self):
        size = self._pair_box()
        shown = self.graded if self.graded is not None else self.frame_a
        if shown is not None:
            self.compare_a.configure(text="")
            self._show(self.compare_a, shown, "compare-a", size)
        if self.frame_b is None:
            self.compare_b.configure(image="", text="Open the reference picture.")
        else:
            self.compare_b.configure(text="")
            self._show(self.compare_b, self.frame_b, "compare-b", size)
        self._draw_table()
        sentence = "The strip is the reference color table. Apply table moves your color a short way toward it. The light moves less. Shapes stay."
        if self.info_a is not None and self.info_b is not None:
            self.compare_note.configure(text=light.compare_text(self.info_a, self.info_b) + "\n" + sentence)
        else:
            self.compare_note.configure(text=sentence)

    def _pair_box(self):
        self.root.update_idletasks()
        width = max(self.stage.winfo_width(), 760)
        height = max(self.stage.winfo_height(), 460)
        return max(260, (width - 80) // 2), max(220, height - 80)

    def _draw_histogram(self):
        colors = self.colors()
        canvas = self.histogram
        canvas.configure(bg=colors["side"])
        canvas.delete("all")
        counts = (self.info_a or {}).get("histogram") or []
        if not counts:
            canvas.create_text(12, 24, anchor="w", fill=colors["muted"], text="Opens with the frame.", font=(self.font_name, 11))
            return
        top = max(counts) or 1
        width = max(canvas.winfo_width(), 190)
        gap = 4
        bar = max(8, (width - 16 - gap * 9) // 10)
        for index, count in enumerate(counts):
            height = int(88 * count / top)
            x = 8 + index * (bar + gap)
            canvas.create_rectangle(x, 100 - height, x + bar, 100, fill=colors["button"], outline=colors["button"])

    def _draw_meters(self):
        colors = self.colors()
        canvas = self.meters
        canvas.configure(bg=colors["side"])
        canvas.delete("all")
        info = self.info_fixed or self.info_a
        rows = (
            ("Brightness", None if not info else info["brightness"] / 255.0),
            ("Contrast", None if not info else min(info["contrast"] / 90.0, 1)),
            ("Warmth", None if not info else max(0, min(1, (info["warmth"] + 1) / 2))),
        )
        for index, (label, amount) in enumerate(rows):
            y = 8 + index * 28
            canvas.create_text(2, y + 6, anchor="w", fill=colors["muted"], text=label, font=(self.font_name, 10))
            canvas.create_rectangle(92, y, 270, y + 12, fill=colors["track"], outline=colors["track"])
            if amount is not None:
                canvas.create_rectangle(92, y, 92 + int(178 * amount), y + 12, fill=colors["button"], outline=colors["button"])

    def _draw_palette(self):
        colors = self.colors()
        canvas = self.palette
        canvas.configure(bg=colors["side"])
        canvas.delete("all")
        info = self.info_fixed or self.info_a
        found = (info or {}).get("palette") or []
        if not found:
            canvas.create_text(4, 20, anchor="w", fill=colors["muted"], text="No frame yet.", font=(self.font_name, 11))
            return
        x = 4
        for item in found[:5]:
            block = max(36, int(250 * item["share"]))
            red, green, blue = item["rgb"]
            fill = "#%02x%02x%02x" % (red, green, blue)
            canvas.create_rectangle(x, 8, x + block, 44, fill=fill, outline=fill)
            x += block + 4
        faults = ", ".join(info["defects"]) if info["defects"] else "none"
        text = "brightness %s (%s)\ncontrast %s (%s)\n%s, about %s K\nfaults: %s" % (
            info["brightness"],
            info["brightness_label"],
            info["contrast"],
            info["contrast_label"],
            info["temperature_label"],
            info["kelvin"],
            faults,
        )
        if self.fixes and self.step == "repair":
            text = "did: %s\n%s" % (", ".join(self.fixes), text)
        self.reading.configure(text=text, wraplength=260)

    def open_frame(self):
        path = filedialog.askopenfilename(parent=self.root, title="Open frame", filetypes=IMAGE_TYPES)
        if path:
            self.load_path(path, "a")

    def open_second(self):
        path = filedialog.askopenfilename(parent=self.root, title="Open second frame", filetypes=IMAGE_TYPES)
        if path:
            self.load_path(path, "b")

    def load_path(self, path, slot):
        self.set_status("Reading the frame...")
        self.root.update_idletasks()
        try:
            rgb = light.load_image(path)
            info = light.analyze(rgb)
            if slot == "b":
                self.frame_b = rgb
                self.info_b = info
                self.path_b = str(path)
                self.graded = None
                self.luts = [1] if self.frame_a is not None else None
                self.show_step("compare", animate=True)
            else:
                self.frame_a = rgb
                self.info_a = info
                self.path_a = str(path)
                self.fixed = None
                self.info_fixed = None
                self.fixes = []
                self.graded = None
                self.full_fixed = None
                self.fast_original = None
                self.fast_fixed = None
                self.strength_value = 100
                self.luts = [1] if self.frame_b is not None else None
                self.show_step("frame", animate=False)
            self.set_status("Measured %s." % Path(path).name)
            self._fill()
        except Exception as error:
            self._open_failed(error)

    def _open_failed(self, error):
        text = str(error)
        if "Application Control" in text or "DLL load failed" in text or "_pillow" in text or "_imaging" in text:
            message = "Windows blocked the picture helper, and the system reader could not open this file."
        else:
            message = "Could not open that picture."
        self.set_status(message)
        messagebox.showerror("Sableluma", message + "\n\n" + text, parent=self.root)

    def _active_reference(self):
        if self.reference_key == "frame" and self.info_b is not None:
            return light.reference_from_frame(self.info_b)
        return light.reference_by_key(self.reference_key)

    def open_repair(self):
        if self.frame_a is None:
            self.set_status("Open a frame first.")
            return
        if self.reference_key == "frame" and self.info_b is None:
            self.set_status("Open a second frame before using it as the light.")
            self.show_step("compare", animate=True)
            return
        try:
            already = self.step == "repair"
            seen = self._view_rgb("repair") if already else None
            if already and seen is not None:
                self._cover(seen)
                self.root.update()
            reference = self._active_reference()
            repaired, fixes = light.repair_with_reference(self.frame_a, reference)
            self._remember_grade(repaired)
            self.fixes = fixes
            self.info_fixed = light.analyze(repaired)
            if already and seen is not None:
                self._fill()
                self._play_glass(seen, self._view_rgb("repair"))
            else:
                self.show_step("repair")
            self.set_status("Aimed at %s." % reference["label"])
        except Exception as error:
            self._open_failed(error)

    def apply_table(self):
        if self.frame_a is None or self.frame_b is None:
            self.set_status("Open your frame, then the reference whose colors you want.")
            if self.frame_a is not None:
                self.show_step("compare", animate=True)
            return
        try:
            seen = self._view_rgb("compare")
            if seen is not None:
                self._cover(seen)
                self.root.update()
            graded, tables = light.match_color(self.frame_a, self.frame_b)
            self._remember_grade(graded)
            self.graded = graded
            self.luts = [1]
            self.fixes = ["color table"]
            self.info_fixed = light.analyze(graded)
            if self.step != "compare":
                self.step = "compare"
                self._mark_step()
                self._sync_actions()
                self.views["compare"].place(x=0, y=0, relwidth=1, relheight=1)
                self.veil.lift()
            self._fill()
            arrived = self._view_rgb("compare")
            if seen is not None and arrived is not None:
                self._play_glass(seen, arrived)
            self.set_status("The color table is on your frame. The shapes stayed.")
        except Exception as error:
            self._open_failed(error)

    def _draw_table(self):
        canvas = self.table
        colors = self.colors()
        canvas.configure(bg=colors["stage"])
        canvas.delete("all")
        if not self.luts:
            canvas.create_text(8, 18, anchor="w", fill=colors["muted"], text="The color table appears with the reference.", font=(self.font_name, 11))
            return
        width = max(self.stage.winfo_width() - 80, canvas.winfo_width() - 8, 520)
        strip = light.color_table_strip(self.frame_b, width=width, height=28)
        track = np.empty((36, strip.shape[1], 3), dtype=np.uint8)
        track[:] = (36, 46, 66)
        track[4:32, :] = strip
        self.photos["table"] = photo_from_rgb(track)
        canvas.create_image(0, 4, anchor="nw", image=self.photos["table"])
        self.compare_note.configure(wraplength=max(width, 480))

    def _about_board(self):
        width = max(self.stage.winfo_width(), 760)
        height = max(self.stage.winfo_height(), 420)
        board = np.empty((height, width, 3), dtype=np.uint8)
        board[:] = (18, 24, 38)
        card_w = min(560, width - 48)
        card_h = min(420, height - 48)
        x0 = max(0, (width - card_w) // 2)
        y0 = max(0, (height - card_h) // 2)
        board[y0:y0 + card_h, x0:x0 + card_w] = (44, 58, 82)
        board[y0:y0 + 4, x0:x0 + card_w] = (168, 180, 208)
        if getattr(self, "logo_rgb", None) is not None:
            mark = fit_rgb(self.logo_rgb, 96, 96)
            my = y0 + 36
            mx = x0 + (card_w - mark.shape[1]) // 2
            board[my:my + mark.shape[0], mx:mx + mark.shape[1]] = mark
        return board

    def _view_rgb(self, name):
        if name == "about":
            return self._about_board()
        if self.frame_a is None:
            return None
        self.root.update_idletasks()
        width = max(self.stage.winfo_width(), 760)
        height = max(self.stage.winfo_height(), 420)
        if name == "repair" and self.fixed is not None:
            half = (max(260, (width - 24) // 2), max(220, height - 20))
            left = self._board(self.frame_a, half)
            right = self._board(self.fixed, half)
            board = np.empty((half[1], left.shape[1] + right.shape[1] + 12, 3), dtype=np.uint8)
            board[:] = self.colors()["mat"]
            board[:, : left.shape[1]] = left
            board[:, left.shape[1] + 12:] = right
            return board
        if name == "compare" and self.frame_b is not None:
            half = (max(260, (width - 24) // 2), max(220, height - 20))
            shown = self.graded if self.graded is not None else self.frame_a
            left = self._board(shown, half)
            right = self._board(self.frame_b, half)
            board = np.empty((half[1], left.shape[1] + right.shape[1] + 12, 3), dtype=np.uint8)
            board[:] = self.colors()["mat"]
            board[:, : left.shape[1]] = left
            board[:, left.shape[1] + 12:] = right
            return board
        return self._board(self.frame_a, (max(480, width - 24), max(280, height - 20)))

    def _box_blur(self, rgb, radius):
        src = np.asarray(rgb, dtype=np.float32)
        padded = np.pad(src, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
        integral = np.cumsum(np.cumsum(padded, axis=0), axis=1)
        integral = np.pad(integral, ((1, 0), (1, 0), (0, 0)), mode="constant")
        height, width = src.shape[:2]
        y_index = np.arange(height)[:, None]
        x_index = np.arange(width)[None, :]
        total = (
            integral[y_index + 2 * radius + 1, x_index + 2 * radius + 1]
            - integral[y_index, x_index + 2 * radius + 1]
            - integral[y_index + 2 * radius + 1, x_index]
            + integral[y_index, x_index]
        )
        return total / float((2 * radius + 1) ** 2)

    def _frost(self, rgb):
        height, width = rgb.shape[:2]
        small_h = max(24, height // 4)
        small_w = max(24, width // 4)
        rows = np.linspace(0, height - 1, small_h).astype(np.int32)
        cols = np.linspace(0, width - 1, small_w).astype(np.int32)
        soft = self._box_blur(rgb[rows][:, cols], 2)
        back_rows = np.linspace(0, small_h - 1, height).astype(np.int32)
        back_cols = np.linspace(0, small_w - 1, width).astype(np.int32)
        return np.clip(soft[back_rows][:, back_cols], 0, 255).astype(np.uint8)

    def _cover(self, rgb):
        frame = self._fit_stage(rgb)
        self.photos["veil"] = photo_from_rgb(frame)
        self.veil.configure(image=self.photos["veil"])
        self.veil.place(x=0, y=0, relwidth=1, relheight=1)
        self.veil.lift()

    def _fit_stage(self, rgb):
        width = max(self.stage.winfo_width(), 700)
        height = max(self.stage.winfo_height(), 400)
        rows = np.linspace(0, rgb.shape[0] - 1, height).astype(np.int32)
        cols = np.linspace(0, rgb.shape[1] - 1, width).astype(np.int32)
        return np.ascontiguousarray(rgb[rows][:, cols])

    def _logo_plate(self, side):
        plate = np.empty((side, side, 3), dtype=np.uint8)
        plate[:] = (26, 34, 51)
        if getattr(self, "logo_rgb", None) is None:
            return plate
        mark = fit_rgb(self.logo_rgb, side - 24, side - 24)
        y = (side - mark.shape[0]) // 2
        x = (side - mark.shape[1]) // 2
        plate[y:y + mark.shape[0], x:x + mark.shape[1]] = mark
        return plate

    def _open_with_logo(self):
        if getattr(self, "logo_rgb", None) is None:
            return
        splash = tk.Frame(self.root, bg=DARK["bg"])
        splash.place(x=0, y=0, relwidth=1, relheight=1)
        splash.lift()
        mark = tk.Label(splash, bd=0, highlightthickness=0, bg=DARK["bg"])
        mark.place(relx=0.5, rely=0.43, anchor="center")
        title = tk.Label(splash, text="Sableluma", bg=DARK["bg"], fg=DARK["muted"], font=(self.font_name, 28, "bold"))
        title.place(relx=0.5, rely=0.67, anchor="center")
        sharp = self._logo_plate(240)
        plates = []
        for radius in (5, 2):
            plates.append(np.clip(self._box_blur(sharp, radius), 0, 255).astype(np.uint8))
        plates.append(sharp)
        self.play_token += 1
        token = self.play_token

        def tick(index=0):
            if not splash.winfo_exists():
                return
            if token != self.play_token:
                splash.destroy()
                return
            if index < len(plates):
                self.photos["splash"] = photo_from_rgb(plates[index])
                mark.configure(image=self.photos["splash"])
                if index >= 1:
                    title.configure(fg=DARK["ink"])
                self.root.after(18, lambda: tick(index + 1))
                return
            self.root.after(70, splash.destroy)

        tick()

    def _play_glass(self, old_rgb, new_rgb):
        old_rgb = self._fit_stage(old_rgb)
        new_rgb = self._fit_stage(new_rgb)
        self._cover(old_rgb)
        self.play_token += 1
        token = self.play_token

        def begin():
            if token != self.play_token:
                return
            frosted_old = self._frost(old_rgb)
            frosted_new = self._frost(new_rgb)
            steps = 6
            width = old_rgb.shape[1]

            def tick(i=1):
                if token != self.play_token:
                    return
                amount = i / float(steps)
                if amount < 0.34:
                    blend = amount / 0.34
                    mixed = old_rgb.astype(np.float32) * (1.0 - blend) + frosted_old.astype(np.float32) * blend
                elif amount < 0.67:
                    blend = (amount - 0.34) / 0.33
                    mixed = frosted_old.astype(np.float32) * (1.0 - blend) + frosted_new.astype(np.float32) * blend
                    position = int(blend * (width - 1))
                    fine = np.exp(-((np.arange(width) - position) / max(4.0, width * 0.007)) ** 2)
                    mixed = mixed + fine[None, :, None] * 18.0
                else:
                    blend = (amount - 0.67) / 0.33
                    mixed = frosted_new.astype(np.float32) * (1.0 - blend) + new_rgb.astype(np.float32) * blend
                frame = np.clip(mixed, 0, 255).astype(np.uint8)
                self.photos["veil"] = photo_from_rgb(frame)
                self.veil.configure(image=self.photos["veil"])
                self.veil.lift()
                if i < steps:
                    self.root.after(12, lambda: tick(i + 1))
                    return
                self.veil.place_forget()

            tick()

        self.root.after(1, begin)

    def save_image(self):
        rgb = self._blended()
        if rgb is None:
            self.set_status("Open a frame first.")
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="Save image", defaultextension=".png", initialfile="repaired.png", filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg")])
        if not path:
            return
        try:
            saved = light.save_image(path, rgb)
        except Exception as error:
            self.set_status("Could not save.")
            self._open_failed(error)
            return
        self.set_status("Saved %s." % Path(saved).name)

    def save_report(self):
        if self.frame_a is None or self.info_a is None:
            self.set_status("Open a frame first.")
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="Save report", defaultextension=".png", initialfile="light-report.png", filetypes=[("PNG", "*.png")])
        if not path:
            return
        frames = [("Frame A", self.frame_a, self.info_a)]
        graded = self._blended()
        if graded is not None and self.full_fixed is not None and self.info_fixed is not None:
            frames.append(("Repaired", graded, self.info_fixed))
        if self.frame_b is not None and self.info_b is not None:
            frames.append(("Frame B", self.frame_b, self.info_b))
        try:
            light.save_report(path, frames)
        except Exception as error:
            self.set_status("Could not save the report.")
            self._open_failed(error)
            return
        self.set_status("Saved the report.")


def main():
    relaunch_without_console()
    if _LIGHT_ERROR:
        report_start_failure(_LIGHT_ERROR)
        return
    root = None
    try:
        root = tk.Tk()
        App(root)
        root.mainloop()
    except Exception:
        import traceback

        report_start_failure(traceback.format_exc(), root)


if __name__ == "__main__":
    main()