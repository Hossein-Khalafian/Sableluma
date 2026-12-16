import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import light


def solid(color, size=80):
    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    canvas[:, :] = color
    return canvas


def noise(low, high, size=80, seed=1):
    rng = np.random.default_rng(seed)
    return rng.integers(low, high, size=(size, size, 3), dtype=np.uint8)


class MeasureTests(unittest.TestCase):
    def test_dark_frame_is_underexposed(self):
        info = light.analyze(solid((20, 20, 20)))
        self.assertEqual(info["brightness_label"], "dark")
        self.assertIn("underexposed", info["defects"])
        self.assertEqual(len(info["histogram"]), 10)

    def test_bright_frame_is_overexposed(self):
        info = light.analyze(solid((230, 230, 230)))
        self.assertEqual(info["brightness_label"], "bright")
        self.assertIn("overexposed", info["defects"])

    def test_flat_frame_is_soft(self):
        info = light.analyze(noise(100, 112, seed=2))
        self.assertEqual(info["contrast_label"], "soft")
        self.assertIn("flat light", info["defects"])

    def test_stripes_are_harsh(self):
        canvas = np.zeros((80, 80, 3), dtype=np.uint8)
        canvas[:, ::2] = 255
        info = light.analyze(canvas)
        self.assertEqual(info["contrast_label"], "harsh")
        self.assertGreater(info["contrast"], 75)

    def test_red_frame_is_warm(self):
        info = light.analyze(solid((200, 70, 40)))
        self.assertEqual(info["temperature_label"], "warm")
        self.assertIn("warm cast", info["defects"])
        self.assertLess(info["kelvin"], 5000)

    def test_blue_frame_is_cool(self):
        info = light.analyze(solid((40, 80, 200)))
        self.assertEqual(info["temperature_label"], "cool")
        self.assertIn("cool cast", info["defects"])
        self.assertGreater(info["kelvin"], 7000)

    def test_gray_frame_is_neutral(self):
        info = light.analyze(solid((120, 120, 120)))
        self.assertEqual(info["temperature_label"], "neutral")
        self.assertNotIn("warm cast", info["defects"])
        self.assertNotIn("cool cast", info["defects"])

    def test_palette_finds_two_fields(self):
        canvas = np.zeros((40, 40, 3), dtype=np.uint8)
        canvas[:, :20] = (220, 30, 30)
        canvas[:, 20:] = (20, 40, 210)
        found = light.palette(canvas, k=2)
        self.assertGreaterEqual(len(found), 2)
        shares = sorted(item["share"] for item in found)
        self.assertGreater(shares[-1], 0.3)
        reds = [item for item in found if item["rgb"][0] > item["rgb"][2] + 40]
        blues = [item for item in found if item["rgb"][2] > item["rgb"][0] + 40]
        self.assertTrue(reds and blues)

    def test_histogram_counts_every_pixel(self):
        canvas = solid((10, 10, 10), size=20)
        info = light.measure(canvas)
        self.assertEqual(sum(info["histogram"]), 20 * 20)


class FixTests(unittest.TestCase):
    def test_dark_frame_gets_brighter(self):
        before = solid((24, 24, 24))
        after, fixes = light.fix_light(before)
        self.assertIn("exposure", fixes)
        self.assertGreater(light.measure(after)["brightness"], light.measure(before)["brightness"] + 30)

    def test_warm_frame_loses_the_cast(self):
        before = solid((190, 90, 40))
        after, fixes = light.fix_light(before)
        self.assertIn("white balance", fixes)
        self.assertEqual(light.measure(after)["temperature_label"], "neutral")

    def test_cool_frame_loses_the_cast(self):
        before = solid((40, 90, 190))
        after, fixes = light.fix_light(before)
        self.assertIn("white balance", fixes)
        self.assertEqual(light.measure(after)["temperature_label"], "neutral")

    def test_flat_frame_gains_contrast(self):
        before = noise(108, 116, seed=4)
        after, fixes = light.fix_light(before)
        self.assertIn("lift contrast", fixes)
        self.assertGreater(light.measure(after)["contrast"], light.measure(before)["contrast"] * 2)

    def test_harsh_frame_gets_softer(self):
        before = np.zeros((80, 80, 3), dtype=np.uint8)
        before[:, ::2] = 255
        after, fixes = light.fix_light(before)
        self.assertIn("soften contrast", fixes)
        self.assertLess(light.measure(after)["contrast"], light.measure(before)["contrast"] - 15)

    def test_healthy_frame_is_left_alone(self):
        ramp = np.linspace(40, 210, 80, dtype=np.float32)
        mixed = np.repeat(ramp[:, None], 80, axis=1)
        mixed = np.repeat(mixed[:, :, None], 3, axis=2).astype(np.uint8)
        info = light.measure(mixed)
        self.assertNotIn("warm cast", info["defects"])
        self.assertNotIn("cool cast", info["defects"])
        self.assertEqual(info["brightness_label"], "balanced")
        self.assertEqual(info["contrast_label"], "medium")
        after, fixes = light.fix_light(mixed)
        self.assertEqual(fixes, ["already balanced"])
        self.assertTrue(np.array_equal(after, mixed))

    def test_dark_and_warm_gets_both_repairs(self):
        before = solid((70, 24, 12))
        after, fixes = light.fix_light(before)
        self.assertIn("white balance", fixes)
        self.assertIn("exposure", fixes)
        before_info = light.measure(before)
        after_info = light.measure(after)
        self.assertGreater(after_info["brightness"], before_info["brightness"])
        self.assertLess(abs(after_info["warmth"]), abs(before_info["warmth"]))


class ReportTests(unittest.TestCase):
    def test_compare_says_which_frame_is_darker(self):
        dark = light.analyze(solid((30, 30, 30)))
        bright = light.analyze(solid((200, 200, 200)))
        text = light.compare_text(dark, bright)
        self.assertIn("darker", text)
        stripes = np.zeros((80, 80, 3), dtype=np.uint8)
        stripes[:, ::2] = 255
        contrast = light.compare_text(light.analyze(solid((120, 120, 120))), light.analyze(stripes))
        self.assertIn("harder", contrast)

    def test_load_and_save_roundtrip(self):
        original = solid((12, 80, 140), size=30)
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "frame.jpg"
            Image.fromarray(original, "RGB").save(source, quality=95)
            loaded = light.load_image(source)
            self.assertEqual(loaded.shape, original.shape)
            self.assertLess(abs(int(loaded.mean()) - int(original.mean())), 8)

    def test_report_file_is_a_real_picture(self):
        first = solid((30, 20, 16))
        second = solid((40, 90, 180))
        frames = [
            ("Frame A", first, light.analyze(first)),
            ("Frame B", second, light.analyze(second)),
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.png"
            light.save_report(path, frames)
            self.assertGreater(path.stat().st_size, 5000)
            with Image.open(path) as opened:
                self.assertGreater(opened.size[0], 400)
                self.assertIn(opened.mode, ("RGB", "RGBA"))


if __name__ == "__main__":
    unittest.main()