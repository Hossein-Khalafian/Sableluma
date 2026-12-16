# Sableluma

**Author:** Hossein Khalafian  
**Affiliation:** TUMO Labs, Yerevan  
**Project:** TUMO Labs - Milestone 2

## Overview

Sableluma is a desktop tool for analyzing and adjusting the light and color of still photos. It works with image files; it is not a video editor and does not process video clips or timelines.

The measurements and image adjustments are calculated from the image pixels using Python and NumPy. Sableluma does not use generative AI.

The app provides three main steps:

1. **Frame** — open a photo and inspect its visual readings.
2. **Repair** — adjust the photo toward a selected lighting reference.
3. **Match** — compare it with a second photo and gently move its color toward that reference.

## What Sableluma Measures

After opening an image, Sableluma displays:

- **Brightness** — the image's average luminance and a simple brightness category.
- **Contrast** — the spread of luminance values, with a simple contrast category.
- **Approximate color temperature** — a pixel-based warm, neutral, or cool estimate, shown with an approximate Kelvin value.
- **Dominant colors** — a small palette representing the main colors in the image.
- **Histogram** — a view of the image's brightness distribution.
- **Potential issues** — indicators such as underexposure, overexposure, flat or harsh light, warm or cool color cast, crushed shadows, and clipped highlights.

These readings are estimates derived from the image pixels. The Kelvin value is not a calibrated physical measurement of the light source.

## Step 1 — Frame

Choose **Open frame** to load a still image.

Supported image formats:

- PNG
- JPG / JPEG
- WEBP
- TIF / TIFF
- BMP

The selected photo appears in the center. Its brightness, contrast, approximate warmth, histogram, and color palette appear in the side panels.

## Step 2 — Repair

Sableluma can adjust the photo toward one of its lighting references:

| Reference | Color temperature |
|---|---:|
| North light | 6500 K |
| Daylight | 5600 K |
| Tungsten | 3200 K |

North light (6500 K) is selected by default when the app opens.

The repair estimates neutral scene light from areas such as walls and floors, rather than using detected skin areas or bright highlights as its main reference. The image correction is designed to keep the face consistent with the room lighting and to avoid strongly shifting bright lamps.

Use the **Strength** slider to blend between the original and corrected photo:

- **0** — original photo.
- **100** — full correction.
- **Values in between** — a blend of the two.

The Repair page displays the original and corrected images side by side. Use **Save image** to export the result as PNG or JPEG.

## Step 3 — Match

Open a second photo with **Open reference**. The app shows your photo and the reference photo side by side.

Choose **Apply table** to move the color of your photo gently toward the reference. The color adjustment is stronger than the light adjustment, so the reference influences the palette while the image's shapes and composition remain unchanged.

The page also displays a color strip derived from the reference and a short comparison of the two images' brightness, contrast, and warmth.

Use **Strength** to blend the matched result back toward the original. Choose **Save report** to export a PNG report.

## Reports

A saved report can include the original photo, the repaired or matched result (when available), and the second reference photo (when one has been loaded).

The report presents each included image with:

- A brightness histogram.
- Brightness and contrast readings.
- The approximate warm / neutral / cool label and Kelvin estimate.
- A palette showing the dominant colors and their share of the image.

Reports are saved as PNG files.

## Other App Features

- **Dark and Light themes** — switch the appearance from the top bar.
- **Full picture view** — open an image view for a larger inspection.
- **About** — view the project and author information.

## Run Sableluma

### Requirements

- Python installed on your computer.
- Tkinter support included with your Python installation.

### Installation

Download or clone the Sableluma repository from GitHub.

Open a terminal in the project folder and install the required dependencies:

**Windows:**

```powershell
py -m pip install -r requirements.txt
```

**Other platforms:**

```bash
python -m pip install -r requirements.txt
```

### Start the Application

**Windows:**

```powershell
py app.py
```

**Other platforms:**

```bash
python app.py
```

Sableluma opens a native desktop window. It does not open a browser page.

Keep `app.py` and `light.py` together in the same project folder. The desktop interface in `app.py` imports the image-analysis and correction functions from `light.py`.

## Requirements and Dependencies

The project's `requirements.txt` contains:

```text
pillow>=10
numpy>=1.26
matplotlib>=3.8
pytest>=8
```

The dependencies are used as follows:

- **Pillow** — image loading and image export support.
- **NumPy** — pixel-based measurements, image calculations, and adjustments.
- **Matplotlib** — PNG analysis reports.
- **Pytest** — running the project's tests.

Tkinter is used for the desktop interface and is part of Python's standard library on many Windows installations. If Python was installed without Tcl/Tk support, install a Python distribution that includes Tkinter.

## Tests

To run the project's tests, open a terminal in the project folder and execute:

**Windows:**

```powershell
py -m pytest
```

**Other platforms:**

```bash
python -m pytest
```

The tests cover image measurements, lighting corrections, comparisons, and report generation.

## Important Notes

- Sableluma works with still image files only. It does not edit video files or video timelines.
- Brightness, contrast, color temperature, and palette readings are image-based estimates, not a substitute for calibrated cinematography or color-measurement equipment.
- The app does not generate new image content. Its adjustments are computed from the pixels in the loaded photo.