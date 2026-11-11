from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import imagehash
import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity

from ..manifest import Mask


@dataclass
class Comparison:
    ssim: float
    phash_distance: int
    changed_ratio: float  # fração de pixels fora das máscaras que diferem
    passed: bool
    diff_image: str | None = None
    note: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _gray(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("L"), dtype=np.float64) / 255.0


def _mask_array(shape: tuple[int, int], masks: list[Mask]) -> np.ndarray:
    keep = np.ones(shape, dtype=bool)
    for m in masks:
        keep[m.y : m.y + m.h, m.x : m.x + m.w] = False
    return keep


def compare(
    reference: Path, candidate: Path, masks: list[Mask], threshold: float, diff_out: Path | None = None
) -> Comparison:
    ref, cand = _gray(reference), _gray(candidate)
    if ref.shape != cand.shape:
        return Comparison(0.0, 64, 1.0, False, note=f"tamanhos diferentes: {ref.shape[::-1]} vs {cand.shape[::-1]}")

    keep = _mask_array(ref.shape, masks)
    ref_m, cand_m = np.where(keep, ref, 0.0), np.where(keep, cand, 0.0)
    _, ssim_map = structural_similarity(ref_m, cand_m, data_range=1.0, full=True)
    # média só sobre a área não mascarada, senão máscaras grandes inflam o score
    score = float(ssim_map[keep].mean()) if keep.any() else 1.0

    changed = (np.abs(ref_m - cand_m) > 0.1) & keep
    ratio = float(changed.sum() / max(keep.sum(), 1))

    ph = imagehash.phash(Image.fromarray((ref_m * 255).astype(np.uint8))) - imagehash.phash(
        Image.fromarray((cand_m * 255).astype(np.uint8))
    )

    passed = score >= threshold
    diff_name = None
    if diff_out is not None and not passed:
        _write_diff(candidate, changed, keep, diff_out)
        diff_name = diff_out.name
    return Comparison(round(score, 4), int(ph), round(ratio, 4), passed, diff_name)


def _write_diff(candidate: Path, changed: np.ndarray, keep: np.ndarray, out: Path) -> None:
    base = np.asarray(Image.open(candidate).convert("RGB"), dtype=np.float64)
    faded = base * 0.35 + 255 * 0.65
    faded[changed] = [220, 30, 60]
    faded[~keep] = faded[~keep] * 0.6 + np.array([90, 90, 200]) * 0.4
    Image.fromarray(faded.astype(np.uint8)).save(out)
