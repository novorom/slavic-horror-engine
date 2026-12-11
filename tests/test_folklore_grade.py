from PIL import Image

from core.utils.image import _FOLKLORE_TONE, grade_folklore_illustration


def test_grade_is_gentle_and_never_reshapes_the_frame():
    image = Image.new("RGB", (192, 336), (115, 90, 62))
    before = image.getpixel((40, 40))
    result = grade_folklore_illustration(image)
    after = result.getpixel((40, 40))
    assert result.size == image.size
    assert result.mode == "RGB"
    assert 0 < max(abs(a - b) for a, b in zip(after, before)) <= 10
    assert max(after) - min(after) >= max(before) - min(before)


def test_tone_curve_preserves_near_black_detail_and_highlights():
    assert len(_FOLKLORE_TONE) == 256
    assert sorted(_FOLKLORE_TONE) == _FOLKLORE_TONE
    assert _FOLKLORE_TONE[:17] == list(range(17))
    assert _FOLKLORE_TONE[216:] == list(range(216, 256))
    assert _FOLKLORE_TONE[96] < 96
    assert max(abs(level - value) for level, value in enumerate(_FOLKLORE_TONE)) <= 5


def test_grade_keeps_neutral_patches_neutral():
    for value in (8, 24, 50, 95, 220):
        image = Image.new("RGB", (160, 280), (value,) * 3)
        pixel = grade_folklore_illustration(image).getpixel((80, 140))
        assert pixel[0] == pixel[1] == pixel[2]
        assert abs(pixel[0] - value) <= 5
