import io
from pathlib import Path
import sys
import unittest
from PIL import Image, ImageDraw, ImageFont, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/speidel_braumeister"))
from kit_display import read_temperature


class DisplayTest(unittest.TestCase):
    def frame(self, text, inverted=False):
        bg, fg = (24, 245) if inverted else (255, 0)
        image = Image.new("L", (800, 480), bg)
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=17)
        draw.text((604, 25), text, fill=fg, anchor="mm", font=font)
        data = io.BytesIO()
        image.save(data, format="PNG")
        return data.getvalue()

    def test_temperatures_and_backgrounds(self):
        for v in ("12.0", "38.4", "46.4", "64.6", "67.8", "79.3", "100.0",
                  *(f"21.{i}" for i in range(10))):
            for inverted in (True, False):
                with self.subTest(v=v, inverted=inverted):
                    self.assertEqual(read_temperature(self.frame(v+" °C", inverted)), float(v))

    def test_controller_temperature_cells(self):
        fixtures = Path(__file__).parent / "fixtures"
        for filename, expected in (
            ("kit_temperature_21_4.png", 21.4),
            ("kit_temperature_21_5.png", 21.5),
            ("kit_temperature_21_6.png", 21.6),
            ("kit_temperature_23_4.png", 23.4),
        ):
            with Image.open(fixtures / filename) as cell:
                for inverted in (False, True):
                    with self.subTest(filename=filename, inverted=inverted):
                        frame = Image.new("L", (800, 480))
                        frame.paste(ImageOps.invert(cell) if inverted else cell, (563, 9))
                        data = io.BytesIO()
                        frame.save(data, format="PNG")
                        self.assertEqual(read_temperature(data.getvalue()), expected)

    def test_missing_units_or_temperature_remain_unknown(self):
        for value in ("", "21:45", "21.5", "888.8 °C"):
            self.assertIsNone(read_temperature(self.frame(value)))
