"""Read the temperature cell of the 800 × 480 local Braumeister display."""

import io
import re
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat


def _normalized(glyph):
    return glyph.resize((14, 20), Image.Resampling.BILINEAR)


@lru_cache(maxsize=1)
def _references():
    # Pillow bundles the font used here. Both light and bold pixels occur in
    # antialiased frames, depending on the firmware's header background.
    result = {}
    fonts = []
    for size in (15, 17, 20):
        fonts.append(ImageFont.load_default(size=size))
        try:
            fonts.append(ImageFont.truetype("DejaVuSans-Bold.ttf", size))
        except OSError:
            pass
    for font in fonts:
        for stroke in (0, 1):
            for char in "0123456789CF":
                image = Image.new("L", (40, 40))
                ImageDraw.Draw(image).text((4, 3), char, font=font, fill=255, stroke_width=stroke)
                for cutoff in (92, 160):
                    mask = image.point(lambda value: 255 if value >= cutoff else 0)
                    mask = mask.crop(mask.getbbox())
                    result.setdefault(char, []).append((_normalized(mask), mask.width / mask.height))
    # Both digits share a diagonal stroke in the controller's header font.
    # The four extends below its crossbar on the right, the six closes a loop.
    # Keep both at native resolution so neither has to match a substitute font.
    device_digits = {
        "4": (
            "....##...",
            "...###...",
            "...###...",
            "..###....",
            "..###....",
            "..#####..",
            ".###.##..",
            ".###.###.",
            "########.",
            "#########",
            "########.",
            ".....##..",
            ".....##..",
        ),
        "6": (
            "....##..",
            "...###..",
            "...##...",
            "..###...",
            "..###...",
            ".######.",
            ".#######",
            "###..###",
            "###...##",
            ".#######",
            ".######.",
            "...###..",
        ),
    }
    for digit, rows in device_digits.items():
        mask = Image.new("L", (len(rows[0]), len(rows)))
        mask.putdata([255 if pixel == "#" else 0 for row in rows for pixel in row])
        result[digit].append((_normalized(mask), mask.width / mask.height))
    return result


def _recognize(glyph, alphabet):
    sample = _normalized(glyph)
    ratio = glyph.width / glyph.height
    scores = {}
    for char in alphabet:
        scores[char] = min(
            ImageStat.Stat(ImageChops.difference(sample, template)).mean[0] / 255
            + 0.13 * min(1.0, abs(ratio - aspect))
            for template, aspect in _references()[char]
        )
    order = sorted(scores, key=scores.get)
    return order[0], scores[order[0]], scores[order[1]] - scores[order[0]]


def _read_mask(mask):
    columns = mask.getprojection()[0]
    starts = [i for i, used in enumerate(columns) if used and (i == 0 or not columns[i - 1])]
    ends = [i + 1 for i, used in enumerate(columns) if used and (i + 1 == len(columns) or not columns[i + 1])]
    boxes = []
    for left, right in zip(starts, ends):
        band = mask.crop((left, 0, right, mask.height))
        bounds = band.getbbox()
        if bounds and (right - left > 1 or bounds[3] - bounds[1] >= 2):
            boxes.append((left, bounds[1], right, bounds[3]))
    if not 5 <= len(boxes) <= 8:
        return None
    # The degree symbol and unit anchor the reading on the right. A decimal
    # separator is always followed by exactly one digit in this firmware.
    degree, unit = boxes[-2:]
    height = unit[3] - unit[1]
    if not 9 <= height <= 23 or degree[3] > unit[1] + height * .71:
        return None
    if not (2 <= degree[2] - degree[0] <= height * .68):
        return None
    unit_char, unit_error, _ = _recognize(mask.crop(unit), "CF")
    if unit_error > .40:
        return None
    chars = []
    errors = []
    for left, top, right, bottom in boxes[:-2]:
        h, w = bottom - top, right - left
        if h <= height * .43 and bottom >= unit[3] - 3 and w <= height * .52:
            chars.append(".")
        elif not chars and h < height * .38 and w > h and bottom < unit[3] - 2:
            chars.append("-")
        elif height * .70 <= h <= height * 1.28 and abs(bottom - unit[3]) <= 3:
            char, error, margin = _recognize(mask.crop((left, top, right, bottom)), "0123456789")
            if error > .41 or margin < .007:
                return None
            chars.append(char)
            errors.append(error)
        else:
            return None
    reading = "".join(chars)
    if not re.fullmatch(r"-?\d{1,3}\.\d", reading):
        return None
    value = float(reading)
    celsius = value if unit_char == "C" else round((value - 32) * 5 / 9, 1)
    if not -30 <= celsius <= 130:
        return None
    return celsius, max(errors, default=1) + .25 * unit_error


def read_temperature(frame):
    """Return degrees Celsius, or None if the frame cannot be read reliably."""
    with Image.open(io.BytesIO(frame)) as image:
        if image.size != (800, 480):
            return None
        # Inside the separators between heater, temperature and clock. Do not
        # decode, store or expose the rest of the user's screen.
        cell = image.crop((563, 9, 645, 40)).convert("L")
    votes = {}
    for light_text in (True, False):
        for cutoff in (145, 172, 195, 216):
            mask = cell.point(lambda v: 255 if (v if light_text else 255 - v) >= cutoff else 0)
            result = _read_mask(mask)
            if result is not None:
                value, error = result
                votes.setdefault(value, []).append(error)
    if not votes:
        return None
    ranked = sorted(votes, key=lambda value: (-len(votes[value]), min(votes[value])))
    if len(votes[ranked[0]]) < 2 or (len(ranked) > 1 and len(votes[ranked[1]]) == len(votes[ranked[0]])):
        return None
    return ranked[0]
