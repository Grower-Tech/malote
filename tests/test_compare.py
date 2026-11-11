import numpy as np
from PIL import Image, ImageDraw

from malote.manifest import Mask
from malote.vision.compare import compare


def window(path, text="Olá", clock="12:00"):
    img = Image.new("RGB", (320, 200), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([20, 40, 300, 180], outline="black", width=2)
    d.text((40, 80), text, fill="black")
    d.text((250, 10), clock, fill="black")
    img.save(path)
    return path


def test_identical(tmp_path):
    a, b = window(tmp_path / "a.png"), window(tmp_path / "b.png")
    c = compare(a, b, [], 0.97, tmp_path / "d.png")
    assert c.passed and c.ssim == 1.0 and c.diff_image is None


def test_different_text_detected(tmp_path):
    a, b = window(tmp_path / "a.png"), window(tmp_path / "b.png", text="Erro de fonte!!")
    c = compare(a, b, [], 0.99, tmp_path / "d.png")
    assert not c.passed and c.changed_ratio > 0
    assert (tmp_path / "d.png").exists()


def test_mask_ignores_region(tmp_path):
    a, b = window(tmp_path / "a.png"), window(tmp_path / "b.png", clock="23:59")
    assert not compare(a, b, [], 0.999).passed
    assert compare(a, b, [Mask(x=240, y=0, w=80, h=30)], 0.999).passed


def test_size_mismatch(tmp_path):
    a = window(tmp_path / "a.png")
    Image.fromarray(np.zeros((100, 100, 3), dtype=np.uint8)).save(tmp_path / "b.png")
    c = compare(a, tmp_path / "b.png", [], 0.9)
    assert not c.passed and "tamanhos" in c.note
