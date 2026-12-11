from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageOps


def cover_resize(image: Image.Image, target_size: tuple[int, int]) -> Image.Image:
    image = ImageOps.exif_transpose(image).convert("RGB")
    target_width, target_height = target_size
    target_ratio = target_width / target_height
    image_ratio = image.width / image.height

    # Use letterbox (add black bars) instead of crop to preserve proportions
    if image_ratio > target_ratio:
        # Image is wider than target - scale by height
        new_height = target_height
        new_width = int(target_height * image_ratio)
        image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
        # Crop width if needed
        if new_width > target_width:
            left = (new_width - target_width) // 2
            image = image.crop((left, 0, left + target_width, target_height))
    else:
        # Image is taller than target - scale by width
        new_width = target_width
        new_height = int(target_width / image_ratio)
        image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
        # Crop height if needed
        if new_height > target_height:
            top = (new_height - target_height) // 2
            image = image.crop((0, top, target_width, top + target_height))

    return image


def verify_image(path: Path, expected_size: tuple[int, int]) -> bool:
    try:
        with Image.open(path) as image:
            image.load()
            return image.size == expected_size
    except Exception:
        return False


def is_usable_illustration(image: Image.Image) -> bool:
    """Reject featureless, near-black or near-white frames, not dark artwork."""
    from PIL import ImageStat

    gray = image.convert("L").resize((96, 96))
    stats = ImageStat.Stat(gray)
    histogram = gray.histogram()
    count = gray.width * gray.height
    return (
        stats.stddev[0] >= 8.0
        and sum(histogram[48:]) >= 0.06 * count
        and sum(histogram[:235]) >= 0.02 * count
    )


# Anchor the curve at the darkest and brightest levels. The middle shadows
# get dimension without hiding faces or objects already near black.
_FOLKLORE_TONE_POINTS = ((0, 0), (16, 16), (40, 37), (96, 91),
                         (160, 157), (216, 216), (255, 255))
_FOLKLORE_TONE = [
    round(y0 + (y1 - y0) * (level - x0) / (x1 - x0))
    for (x0, y0), (x1, y1) in zip(_FOLKLORE_TONE_POINTS, _FOLKLORE_TONE_POINTS[1:])
    for level in range(x0, x1)
] + [255]


def grade_folklore_illustration(image: Image.Image) -> Image.Image:
    """Finish an RGB illustration once, before captions, motion, and encoding."""
    toned = image.convert("RGB").point(_FOLKLORE_TONE * 3)
    color = ImageEnhance.Color(toned).enhance(1.08)
    return color.filter(ImageFilter.UnsharpMask(
        radius=max(0.6, min(image.size) / 1080), percent=8, threshold=4,
    ))
