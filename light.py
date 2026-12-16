"""Measure a frame's light and repair the common faults.

The numbers come from the pixels. Nothing here is generative.
"""

from __future__ import annotations

from pathlib import Path

import os
import struct
import zlib

import numpy as np

MAX_SIDE = 4096


def resample_rgb(rgb, new_h, new_w):
    """Resize without the blocky steps of picking single pixels."""
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    height, width = rgb.shape[:2]
    new_h = max(1, int(new_h))
    new_w = max(1, int(new_w))
    if new_h == height and new_w == width:
        return rgb
    try:
        from PIL import Image

        image = Image.fromarray(rgb, "RGB").resize((new_w, new_h), Image.Resampling.LANCZOS)
        return np.ascontiguousarray(image, dtype=np.uint8)
    except Exception:
        pass
    if new_h <= height and new_w <= width:
        y_index = np.minimum((np.arange(height) * new_h) // max(height, 1), new_h - 1)
        x_index = np.minimum((np.arange(width) * new_w) // max(width, 1), new_w - 1)
        total = np.zeros((new_h, new_w, 3), dtype=np.float64)
        count = np.zeros((new_h, new_w, 1), dtype=np.float64)
        np.add.at(total, (y_index[:, None], x_index[None, :]), rgb)
        np.add.at(count, (y_index[:, None], x_index[None, :]), 1.0)
        return np.clip(total / np.maximum(count, 1.0), 0, 255).astype(np.uint8)
    y = np.linspace(0, height - 1, new_h)
    x = np.linspace(0, width - 1, new_w)
    y0 = np.floor(y).astype(np.int32)
    x0 = np.floor(x).astype(np.int32)
    y1 = np.clip(y0 + 1, 0, height - 1)
    x1 = np.clip(x0 + 1, 0, width - 1)
    wy = (y - y0)[:, None, None]
    wx = (x - x0)[None, :, None]
    top = rgb[y0][:, x0] * (1.0 - wx) + rgb[y0][:, x1] * wx
    bottom = rgb[y1][:, x0] * (1.0 - wx) + rgb[y1][:, x1] * wx
    return np.clip(top * (1.0 - wy) + bottom * wy, 0, 255).astype(np.uint8)


def blend_rgb(original, corrected, amount):
    """0 keeps the picture. 1 is the full correction."""
    amount = float(np.clip(amount, 0.0, 1.0))
    source = np.asarray(original, dtype=np.uint8)
    result = np.asarray(corrected, dtype=np.uint8)
    if amount <= 0.001:
        return source
    if amount >= 0.999:
        return result
    mixed = source.astype(np.float32) * (1.0 - amount) + result.astype(np.float32) * amount
    return np.clip(mixed, 0, 255).astype(np.uint8)


def _limit(rgb):
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    height, width = rgb.shape[:2]
    longest = max(height, width)
    if longest <= MAX_SIDE:
        return rgb
    scale = MAX_SIDE / float(longest)
    new_h = max(1, int(round(height * scale)))
    new_w = max(1, int(round(width * scale)))
    return resample_rgb(rgb, new_h, new_w)


def _load_pillow(path):
    from PIL import Image, ImageOps

    image = Image.open(path)
    image = ImageOps.exif_transpose(image)
    image = image.convert("RGB")
    return np.ascontiguousarray(image, dtype=np.uint8)


def _gdiplus():
    import ctypes

    if getattr(_gdiplus, "lib", None) is not None:
        return _gdiplus.lib
    lib = ctypes.windll.gdiplus

    class Startup(ctypes.Structure):
        _fields_ = [
            ("GdiplusVersion", ctypes.c_uint32),
            ("DebugEventCallback", ctypes.c_void_p),
            ("SuppressBackgroundThread", ctypes.c_int),
            ("SuppressExternalCodecs", ctypes.c_int),
        ]

    token = ctypes.c_ulong()
    lib.GdiplusStartup.argtypes = [ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(Startup), ctypes.c_void_p]
    lib.GdiplusStartup.restype = ctypes.c_int
    if lib.GdiplusStartup(ctypes.byref(token), ctypes.byref(Startup(1, None, 0, 0)), None) != 0:
        raise OSError("gdiplus")
    _gdiplus.lib = lib
    _gdiplus.token = token
    return lib


def _load_gdiplus(path):
    import ctypes

    lib = _gdiplus()
    image = ctypes.c_void_p()
    lib.GdipLoadImageFromFile.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.GdipLoadImageFromFile.restype = ctypes.c_int
    if lib.GdipLoadImageFromFile(str(path), ctypes.byref(image)) != 0 or not image.value:
        raise OSError("unreadable")
    width = ctypes.c_uint()
    height = ctypes.c_uint()
    lib.GdipGetImageWidth.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
    lib.GdipGetImageHeight.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
    lib.GdipGetImageWidth.restype = ctypes.c_int
    lib.GdipGetImageHeight.restype = ctypes.c_int
    lib.GdipGetImageWidth(image, ctypes.byref(width))
    lib.GdipGetImageHeight(image, ctypes.byref(height))
    wide, high = int(width.value), int(height.value)

    class Bits(ctypes.Structure):
        _fields_ = [
            ("Width", ctypes.c_uint),
            ("Height", ctypes.c_uint),
            ("Stride", ctypes.c_int),
            ("PixelFormat", ctypes.c_int),
            ("Scan0", ctypes.c_void_p),
            ("Reserved", ctypes.c_void_p),
        ]

    rect = (ctypes.c_int * 4)(0, 0, wide, high)
    bits = Bits()
    lib.GdipBitmapLockBits.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.POINTER(Bits),
    ]
    lib.GdipBitmapLockBits.restype = ctypes.c_int
    lib.GdipBitmapUnlockBits.argtypes = [ctypes.c_void_p, ctypes.POINTER(Bits)]
    lib.GdipDisposeImage.argtypes = [ctypes.c_void_p]
    try:
        if lib.GdipBitmapLockBits(image, rect, 1, 0x00021808, ctypes.byref(bits)) != 0:
            raise OSError("lock")
        stride = int(bits.Stride)
        row = abs(stride)
        start = bits.Scan0
        if stride < 0:
            start = bits.Scan0 + stride * (high - 1)
        raw = ctypes.string_at(start, row * high)
        lib.GdipBitmapUnlockBits(image, ctypes.byref(bits))
    finally:
        lib.GdipDisposeImage(image)
    rows = np.frombuffer(raw, dtype=np.uint8).reshape(high, row)
    bgr = rows[:, : wide * 3].reshape(high, wide, 3)
    return np.ascontiguousarray(bgr[:, :, ::-1])


def load_image(path, readers=None):
    if readers is None:
        readers = [_load_pillow]
        if os.name == "nt":
            readers.append(_load_gdiplus)
    last = "Could not open that picture."
    for reader in readers:
        try:
            return _limit(reader(path))
        except Exception as error:
            last = str(error)
    raise OSError(last)


def _png_bytes(rgb):
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    height, width = rgb.shape[:2]
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(height))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def _save_pillow(path, rgb):
    from PIL import Image

    Image.fromarray(np.ascontiguousarray(rgb, dtype=np.uint8), "RGB").save(path)


def save_image(path, rgb):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _save_pillow(path, rgb)
        return str(path)
    except Exception:
        pass
    if path.suffix.lower() not in {".png"}:
        path = path.with_suffix(".png")
    path.write_bytes(_png_bytes(rgb))
    return str(path)


def brightness_map(rgb):
    pixels = np.asarray(rgb, dtype=np.float32)
    return 0.2126 * pixels[:, :, 0] + 0.7152 * pixels[:, :, 1] + 0.0722 * pixels[:, :, 2]


def _brightness_label(mean):
    if mean < 85:
        return "dark"
    if mean > 170:
        return "bright"
    return "balanced"


def _contrast_label(spread):
    if spread < 40:
        return "soft"
    if spread > 75:
        return "harsh"
    return "medium"


def _temperature(rgb):
    means = np.asarray(rgb, dtype=np.float32).mean(axis=(0, 1))
    red, _green, blue = (float(channel) for channel in means)
    warmth = (red - blue) / (red + blue + 1e-6)
    kelvin = int(round(float(np.clip(6500 - warmth * 9000, 2500, 9500))))
    if warmth > 0.08:
        label = "warm"
    elif warmth < -0.08:
        label = "cool"
    else:
        label = "neutral"
    return label, kelvin, warmth


def _kmeans(data, k, rounds=12):
    rng = np.random.default_rng(0)
    centers = np.empty((k, 3), dtype=np.float32)
    centers[0] = data[int(rng.integers(0, len(data)))]
    closest = np.full(len(data), np.inf, dtype=np.float32)
    for index in range(1, k):
        distance = ((data - centers[index - 1]) ** 2).sum(axis=1)
        closest = np.minimum(closest, distance)
        total = float(closest.sum())
        if total <= 0:
            centers[index] = data[int(rng.integers(0, len(data)))]
            continue
        probs = closest / total
        centers[index] = data[int(rng.choice(len(data), p=probs))]
    labels = np.zeros(len(data), dtype=np.int32)
    for _ in range(rounds):
        distance = ((data[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        labels = distance.argmin(axis=1)
        for index in range(k):
            group = data[labels == index]
            if len(group):
                centers[index] = group.mean(axis=0)
    return centers


def palette(rgb, k=5):
    height, width, _ = rgb.shape
    small = rgb
    if max(height, width) > 160:
        scale = 160 / max(height, width)
        new_h = max(1, int(height * scale))
        new_w = max(1, int(width * scale))
        rows = np.linspace(0, height - 1, new_h).astype(np.int32)
        cols = np.linspace(0, width - 1, new_w).astype(np.int32)
        small = rgb[rows][:, cols]
    pixels = small.reshape(-1, 3).astype(np.float32)
    sample = pixels
    if len(sample) > 4000:
        picker = np.random.default_rng(0)
        sample = sample[picker.choice(len(sample), 4000, replace=False)]
    count = int(min(k, len(sample)))
    centers = _kmeans(sample, count)
    distance = ((pixels[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
    labels = distance.argmin(axis=1)
    colors = []
    total = max(1, len(labels))
    for index in range(count):
        chosen = labels == index
        share = float(chosen.sum()) / total
        if chosen.any():
            center = pixels[chosen].mean(axis=0)
        else:
            center = centers[index]
        colors.append(
            {
                "rgb": tuple(int(np.clip(round(float(channel)), 0, 255)) for channel in center),
                "share": share,
            }
        )
    colors.sort(key=lambda item: item["share"], reverse=True)
    kept = [item for item in colors if item["share"] >= 0.04]
    return kept or colors[:1]


def measure(rgb):
    light = brightness_map(rgb)
    mean = float(light.mean())
    spread = float(light.std())
    label, kelvin, warmth = _temperature(rgb)
    shadow = float((light <= 8).mean())
    highlight = float((light >= 248).mean())
    defects = []
    if mean < 85:
        defects.append("underexposed")
    if mean > 170:
        defects.append("overexposed")
    if spread < 40:
        defects.append("flat light")
    if spread > 75:
        defects.append("harsh light")
    if label == "warm":
        defects.append("warm cast")
    if label == "cool":
        defects.append("cool cast")
    if shadow > 0.08:
        defects.append("crushed shadows")
    if highlight > 0.05:
        defects.append("clipped highlights")
    counts, _edges = np.histogram(light, bins=10, range=(0, 255))
    usable = light[(light > 8) & (light < 230)]
    sample = usable if usable.size >= 16 else light
    midtone = float(np.percentile(sample, 50))
    return {
        "brightness": round(mean, 1),
        "midtone": round(midtone, 1),
        "brightness_label": _brightness_label(mean),
        "contrast": round(spread, 1),
        "contrast_label": _contrast_label(spread),
        "temperature_label": label,
        "kelvin": kelvin,
        "warmth": round(float(warmth), 3),
        "defects": defects,
        "shadow_clip": round(shadow, 3),
        "highlight_clip": round(highlight, 3),
        "histogram": [int(item) for item in counts],
    }


def analyze(rgb):
    info = measure(rgb)
    info["palette"] = palette(rgb)
    return info


def _as_uint(image):
    return np.clip(image, 0, 255).astype(np.uint8)


LIGHTING_REFERENCES = (
    {"key": "north", "label": "North light 6500 K", "kelvin": 6500, "midtone": 112, "brightness": 112, "contrast": 32},
    {"key": "daylight", "label": "Daylight 5600 K", "kelvin": 5600, "midtone": 114, "brightness": 114, "contrast": 34},
    {"key": "tungsten", "label": "Tungsten 3200 K", "kelvin": 3200, "midtone": 108, "brightness": 108, "contrast": 34},
)


def reference_by_key(key):
    for item in LIGHTING_REFERENCES:
        if item["key"] == key:
            return item
    return LIGHTING_REFERENCES[0]


def reference_from_frame(info):
    return {
        "key": "frame",
        "label": "Frame B",
        "kelvin": int(info["kelvin"]),
        "midtone": float(info.get("midtone", info["brightness"])),
        "brightness": float(info["brightness"]),
        "contrast": float(max(30, min(info["contrast"], 58))),
    }


def kelvin_to_warmth(kelvin):
    return float(np.clip((6500.0 - float(kelvin)) / 9000.0, -0.35, 0.4))


def _balance_toward(rgb, target_warmth, amount=0.85, limit=1.45):
    """Move only the red-blue balance. Skin color stays in the picture."""
    image = np.asarray(rgb, dtype=np.float32)
    red = float(image[:, :, 0].mean())
    blue = float(image[:, :, 2].mean())
    current = (red - blue) / (red + blue + 1e-6)
    warmth = current + (float(target_warmth) - current) * float(amount)
    warmth = float(np.clip(warmth, -0.8, 0.8))
    desired = (1.0 + warmth) / max(1e-3, 1.0 - warmth)
    current_ratio = red / max(blue, 1.0)
    scale_red = float(np.sqrt(desired / max(current_ratio, 0.08)))
    scale_red = float(np.clip(scale_red, 1.0 / limit, limit))
    scale_blue = float(np.clip(1.0 / max(scale_red, 0.2), 1.0 / limit, limit))
    image[:, :, 0] *= scale_red
    image[:, :, 2] *= scale_blue
    return image


def _luma_toward(rgb, target_mean, target_spread):
    """Lift or hold the light on luminance, with a shoulder so faces do not burn out."""
    image = np.asarray(rgb, dtype=np.float32)
    luma = brightness_map(image)
    mean = max(float(luma.mean()), 1.0)
    norm = np.clip(luma / 255.0, 0.0, 1.0)
    goal = float(np.clip(target_mean, 90, 150)) / 255.0
    if mean < target_mean:
        gamma = float(np.clip(np.log(max(goal, 0.2)) / np.log(max(mean / 255.0, 0.05)), 0.5, 0.92))
        shaped = np.power(norm, gamma)
    else:
        shaped = norm * float(np.clip(target_mean / mean, 0.72, 1.0))
    shaped = np.where(shaped > 0.78, 0.78 + (shaped - 0.78) * 0.42, shaped)
    center = float(shaped.mean())
    spread = max(float(shaped.std()), 0.02)
    wanted = float(np.clip(target_spread, 28, 58)) / 255.0
    gain = float(np.clip(wanted / spread, 0.9, 1.25))
    shaped = np.clip((shaped - center) * gain + center, 0.0, 1.0)
    ratio = (shaped * 255.0) / np.maximum(luma, 1.0)
    return image * ratio[:, :, None]


def _gray_world(rgb):
    return _balance_toward(rgb, 0.0, amount=1.0, limit=2.4)


def _exposure(rgb, target=132):
    return _luma_toward(rgb, target, 46)


def _stretch(rgb):
    """Open flat light around the current brightness, without crushing black."""
    image = np.asarray(rgb, dtype=np.float32)
    light = brightness_map(image)
    spread = max(float(light.std()), 1.0)
    gain = float(np.clip(48.0 / spread, 1.0, 3.2))
    gain = min(gain, 58.0 / spread)
    if gain < 1.08:
        return image
    mean = float(light.mean())
    target = (light - mean) * gain + mean
    ratio = target / np.maximum(light, 1.0)
    return image * ratio[:, :, None]


def _soften(rgb, amount=0.45):
    image = np.asarray(rgb, dtype=np.float32)
    light = brightness_map(image)
    mean = float(light.mean())
    target = light * (1.0 - amount) + mean * amount
    ratio = target / np.maximum(light, 1.0)
    return image * ratio[:, :, None]


def _srgb_to_linear(channel):
    value = np.asarray(channel, dtype=np.float32) / 255.0
    return np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(channel):
    value = np.asarray(channel, dtype=np.float32)
    encoded = np.where(value <= 0.0031308, value * 12.92, 1.055 * np.power(np.clip(value, 0.0, None), 1.0 / 2.4) - 0.055)
    return np.clip(encoded, 0.0, 1.0)


def _rgb_to_lab(rgb):
    linear = _srgb_to_linear(np.asarray(rgb, dtype=np.uint8))
    red, green, blue = linear[:, :, 0], linear[:, :, 1], linear[:, :, 2]
    x = red * 0.4124564 + green * 0.3575761 + blue * 0.1804375
    y = red * 0.2126729 + green * 0.7151522 + blue * 0.0721750
    z = red * 0.0193339 + green * 0.1191920 + blue * 0.9503041

    def pivot(value):
        delta = 6.0 / 29.0
        return np.where(value > delta ** 3, np.cbrt(value), value / (3.0 * delta ** 2) + 4.0 / 29.0)

    fx, fy, fz = pivot(x / 0.95047), pivot(y), pivot(z / 1.08883)
    light = 116.0 * fy - 16.0
    green_red = 500.0 * (fx - fy)
    blue_yellow = 200.0 * (fy - fz)
    return np.stack((light, green_red, blue_yellow), axis=-1)


def _lab_to_rgb(lab):
    light, green_red, blue_yellow = lab[:, :, 0], lab[:, :, 1], lab[:, :, 2]
    fy = (light + 16.0) / 116.0
    fx = fy + green_red / 500.0
    fz = fy - blue_yellow / 200.0
    delta = 6.0 / 29.0

    def undo(value):
        return np.where(value > delta, value ** 3, 3.0 * delta ** 2 * (value - 4.0 / 29.0))

    x = undo(fx) * 0.95047
    y = undo(fy)
    z = undo(fz) * 1.08883
    red = x * 3.2404542 + y * -1.5371385 + z * -0.4985314
    green = x * -0.9692660 + y * 1.8760108 + z * 0.0415560
    blue = x * 0.0556434 + y * -0.2040259 + z * 1.0572252
    return _linear_to_srgb(np.stack((red, green, blue), axis=-1)) * 255.0


def _match_lut(source, reference, low, high, bins=256):
    """One row of a color table. Input rank on the frame becomes the reference rank."""
    span = max(float(high - low), 1e-6)
    src = np.clip(np.round((np.asarray(source, dtype=np.float32) - low) / span * (bins - 1)), 0, bins - 1).astype(np.int32)
    ref = np.clip(np.round((np.asarray(reference, dtype=np.float32) - low) / span * (bins - 1)), 0, bins - 1).astype(np.int32)
    src_cdf = np.cumsum(np.bincount(src.ravel(), minlength=bins).astype(np.float64))
    ref_cdf = np.cumsum(np.bincount(ref.ravel(), minlength=bins).astype(np.float64))
    src_cdf /= max(src_cdf[-1], 1.0)
    ref_cdf /= max(ref_cdf[-1], 1.0)
    table = np.zeros(bins, dtype=np.float32)
    cursor = 0
    for index in range(bins):
        while cursor < bins - 1 and ref_cdf[cursor] < src_cdf[index]:
            cursor += 1
        table[index] = low + (cursor / float(bins - 1)) * span
    return table


def build_match_luts(target, reference):
    """Read the reference as three color-table rows, the way a 1D LUT is read."""
    frame = _rgb_to_lab(target)
    look = _rgb_to_lab(reference)
    spans = ((0.0, 100.0), (-128.0, 127.0), (-128.0, 127.0))
    return [_match_lut(frame[:, :, channel], look[:, :, channel], low, high) for channel, (low, high) in enumerate(spans)]


def _kelvin_rgb(kelvin):
    """A white chip at this color temperature, divided so green stays 1."""
    import math

    temperature = float(np.clip(kelvin, 1000.0, 40000.0)) / 100.0
    if temperature <= 66.0:
        red = 255.0
        green = 99.4708025861 * math.log(temperature) - 161.1195681661
    else:
        red = 329.698727446 * ((temperature - 60.0) ** -0.1332047592)
        green = 288.1221695283 * ((temperature - 60.0) ** -0.0755148492)
    if temperature >= 66.0:
        blue = 255.0
    elif temperature <= 19.0:
        blue = 0.0
    else:
        blue = 138.5177312231 * math.log(temperature - 10.0) - 305.0447927307
    rgb = np.clip(np.array([red, green, blue], dtype=np.float32), 1.0, 255.0)
    return rgb / rgb[1]


def _skin_mask(image):
    """Pixels that read as skin, so the room light is read from the walls."""
    red, green, blue = image[:, :, 0], image[:, :, 1], image[:, :, 2]
    return (
        (red > 75.0)
        & (green > 40.0)
        & (blue > 20.0)
        & (red > green)
        & (green > blue)
        & ((red - green) > 10.0)
        & ((red - blue) > 18.0)
        & (red < 235.0)
        & (blue < 180.0)
    )


def _scene_white(image):
    """The light on the walls and floor, not the face and not the lamps."""
    luma = brightness_map(image)
    peak = image.max(axis=2)
    floor = image.min(axis=2)
    sat = (peak - floor) / np.maximum(peak, 1.0)
    skin = _skin_mask(image)
    neutral = (sat < 0.16) & (luma > 35.0) & (luma < 200.0) & np.logical_not(skin)
    if int(neutral.sum()) < 24:
        neutral = (sat < 0.35) & (luma > 30.0) & (luma < 210.0) & np.logical_not(skin)
    if int(neutral.sum()) < 24:
        neutral = (luma > 30.0) & (luma < 210.0)
    white = np.maximum(image[neutral].mean(axis=0), 1.0)
    return white / white[1]


_LIGHT_AMOUNT = {"north": 0.55, "daylight": 0.32, "tungsten": 0.34, "frame": 0.36}
_LIGHT_LIMIT = {"north": 1.08, "daylight": 1.05, "tungsten": 1.09, "frame": 1.07}


def _adapt_to_kelvin(rgb, kelvin, key):
    """Move the set toward a real white. The face takes the same light as the room.

    A hole around the skin left the face in the old light, so it looked cut out.
    Lamps still keep their headroom.
    """
    image = np.asarray(rgb, dtype=np.float32).copy()
    source = _scene_white(image)
    gain = _kelvin_rgb(kelvin) / np.maximum(source, 1e-3)
    gain = gain / max(float(gain[1]), 1e-3)
    limit = _LIGHT_LIMIT.get(key, 1.06)
    gain = np.clip(gain, 1.0 / limit, limit)
    amount = _LIGHT_AMOUNT.get(key, 0.32)
    gain = 1.0 + (gain - 1.0) * amount
    luma = brightness_map(image)
    norm = np.clip(luma / 255.0, 0.0, 1.0)
    highlight = np.clip((0.90 - norm) / 0.24, 0.0, 1.0)
    shifted = image * (1.0 + (gain.reshape(1, 1, 3) - 1.0) * highlight[:, :, None])
    before = np.maximum(luma, 1.0)
    after = np.maximum(brightness_map(shifted), 1.0)
    return shifted * (before / after)[:, :, None]


def _lift_mids(rgb, target_key):
    """Move the midtones toward a gray card without opening the shadows on a face.

    One gain across the cheeks and the eye sockets keeps the skin's own shading.
    Only the lamps ease off.
    """
    image = np.asarray(rgb, dtype=np.float32)
    luma = brightness_map(image)
    usable = luma[(luma > 8) & (luma < 230)]
    sample = usable if usable.size >= 16 else luma
    key = float(np.percentile(sample, 50))
    target = float(np.clip(target_key, 96, 124))
    if abs(key - target) < 6.0 or key < 1.0:
        return image
    move = float(np.clip((target - key) * 0.62, -18.0, 28.0))
    gain = float(np.clip((key + move) / key, 0.86, 1.36))
    norm = np.clip(luma / 255.0, 0.0, 1.0)
    # The same curve on a cheek and on a wall. Darkening only the room
    # left the face looking cut out of the picture.
    weight = np.clip((0.80 - norm) / 0.42, 0.0, 1.0)
    weight = weight * np.clip((norm - 0.03) / 0.08, 0.0, 1.0)
    local = 1.0 + (gain - 1.0) * weight
    return image * local[:, :, None]


def match_color(target, reference, color_amount=0.7, light_amount=0.3):
    """Nudge color toward the reference. Light moves less than color, shapes stay."""
    frame = _rgb_to_lab(target)
    look = _rgb_to_lab(reference)
    graded = frame.copy()
    for channel, amount in ((0, light_amount), (1, color_amount), (2, color_amount)):
        src = frame[:, :, channel]
        ref = look[:, :, channel]
        src_mean = float(src.mean())
        ref_mean = float(ref.mean())
        src_std = max(float(src.std()), 1.0)
        ref_std = max(float(ref.std()), 1.0)
        gain = float(np.clip(1.0 + amount * ((ref_std / src_std) - 1.0), 0.92, 1.12))
        shifted = (src - src_mean) * gain + src_mean
        graded[:, :, channel] = shifted + amount * (ref_mean - src_mean)
    return _as_uint(_lab_to_rgb(graded)), [color_amount, light_amount]


def color_table_strip(reference, width=256, height=28):
    """The reference colors, dark to bright. This is the table Match reads."""
    pixels = np.asarray(reference, dtype=np.uint8).reshape(-1, 3)
    order = np.argsort(brightness_map(reference).ravel())
    chosen = pixels[order][np.linspace(0, len(order) - 1, width).astype(np.int32)]
    return np.repeat(chosen[None, :, :], height, axis=0)


def table_strip(tables, width=256, height=28):
    """A neutral ramp sent through the color table, so the LUT can be seen."""
    ramp = np.zeros((height, width, 3), dtype=np.float32)
    level = np.linspace(8.0, 92.0, width, dtype=np.float32)
    ramp[:, :, 0] = level
    spans = ((0.0, 100.0), (-128.0, 127.0), (-128.0, 127.0))
    graded = np.empty_like(ramp)
    for channel, ((low, high), table) in enumerate(zip(spans, tables)):
        span = max(float(high - low), 1e-6)
        index = np.clip(np.round((ramp[:, :, channel] - low) / span * 255.0), 0, 255).astype(np.int32)
        graded[:, :, channel] = table[index]
    return _as_uint(_lab_to_rgb(graded))


def repair_with_reference(rgb, reference):
    """Aim the set at a real light. The face stays in that light, and the lamps keep their headroom."""
    key = reference.get("key", "north")
    work = _adapt_to_kelvin(rgb, reference["kelvin"], key)
    work = _lift_mids(work, reference.get("midtone", 112))
    return _as_uint(work), [reference["label"]]


def fix_light(rgb):
    """Repair casts, exposure, and contrast. Leave a healthy frame alone."""
    work = np.asarray(rgb, dtype=np.float32)
    fixes = []
    info = measure(_as_uint(work))
    if "warm cast" in info["defects"] or "cool cast" in info["defects"]:
        work = _gray_world(work)
        fixes.append("white balance")
    info = measure(_as_uint(work))
    if info["brightness_label"] != "balanced":
        work = _exposure(_as_uint(work))
        fixes.append("exposure")
    info = measure(_as_uint(work))
    if info["contrast_label"] == "soft":
        work = _stretch(_as_uint(work))
        fixes.append("lift contrast")
    elif info["contrast_label"] == "harsh":
        work = _soften(_as_uint(work))
        fixes.append("soften contrast")
    if not fixes:
        return np.asarray(rgb, dtype=np.uint8), ["already balanced"]
    return _as_uint(work), fixes


def compare_text(first, second):
    parts = []
    if first["brightness"] + 12 < second["brightness"]:
        parts.append("Frame A is darker than frame B.")
    elif second["brightness"] + 12 < first["brightness"]:
        parts.append("Frame A is brighter than frame B.")
    else:
        parts.append("The two frames are close in brightness.")
    if first["contrast"] + 10 < second["contrast"]:
        parts.append("Frame B has harder light.")
    elif second["contrast"] + 10 < first["contrast"]:
        parts.append("Frame A has harder light.")
    else:
        parts.append("Their contrast is close.")
    if first["temperature_label"] != second["temperature_label"]:
        parts.append(
            "Frame A reads %s and frame B reads %s."
            % (first["temperature_label"], second["temperature_label"])
        )
    else:
        parts.append("Both read %s." % first["temperature_label"])
    return " ".join(parts)


def save_report(path, frames):
    """frames is a list of (title, rgb array, analysis dict)."""
    import matplotlib

    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    count = max(1, len(frames))
    figure, axes = plt.subplots(count, 3, figsize=(11.2, 3.5 * count), squeeze=False)
    figure.patch.set_facecolor("#14120E")
    for row, (title, rgb, info) in enumerate(frames):
        image_axis, hist_axis, palette_axis = axes[row]
        for axis in (image_axis, hist_axis, palette_axis):
            axis.set_facecolor("#1C1914")
            axis.tick_params(colors="#FBF8F1", labelsize=8)
            for spine in axis.spines.values():
                spine.set_color("#3A3328")
        image_axis.imshow(np.asarray(rgb, dtype=np.uint8))
        image_axis.set_title(title, color="#E8A121", loc="left", fontsize=12)
        image_axis.axis("off")
        hist_axis.bar(range(10), info["histogram"], color="#E8A121")
        hist_axis.set_xlim(-0.5, 9.5)
        hist_axis.set_yticks([])
        hist_axis.set_xlabel("dark to bright", color="#C8BBA8", fontsize=8)
        hist_axis.set_title(
            "brightness %s  %s    contrast %s  %s"
            % (
                info["brightness"],
                info["brightness_label"],
                info["contrast"],
                info["contrast_label"],
            ),
            color="#FBF8F1",
            loc="left",
            fontsize=8,
        )
        colors = info.get("palette") or []
        if colors:
            palette_axis.barh(
                range(len(colors)),
                [item["share"] for item in colors],
                color=[tuple(channel / 255 for channel in item["rgb"]) for item in colors],
            )
            palette_axis.invert_yaxis()
        palette_axis.set_xlim(0, 1)
        palette_axis.set_yticks([])
        palette_axis.set_xlabel("share of the frame", color="#C8BBA8", fontsize=8)
        palette_axis.set_title(
            "%s   about %s K" % (info["temperature_label"], info["kelvin"]),
            color="#FBF8F1",
            loc="left",
            fontsize=8,
        )
    figure.tight_layout()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=120, facecolor=figure.get_facecolor())
    plt.close(figure)