"""Classical (non-learned) wall detection baseline (v0.6).

This is a deliberately simple, deterministic baseline for *clean, axis-aligned, dimensioned*
residential plans. It is NOT a trained model. It exists to (a) give the pipeline a real,
testable first detector and (b) provide metrics that learned models (CubiCasa5K / RPLAN-trained
segmentation, YOLO symbol detection, PaddleOCR) must beat. See docs/AI_PIPELINE.md for
limitations and dataset-licence notes.

Method: morphological opening with long rectangular kernels keeps only thick strokes that are
long in one direction (walls), discarding text, hatching and thin dimension lines. Each
surviving connected component becomes one wall centre-line with measured thickness.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class DetectedWall:
    """A wall centre-line in *pixel* coordinates (image origin top-left, y down)."""

    x1: float
    y1: float
    x2: float
    y2: float
    thickness_px: float
    confidence: float

    @property
    def length_px(self) -> float:
        return float(np.hypot(self.x2 - self.x1, self.y2 - self.y1))

    @property
    def orientation(self) -> str:
        return "h" if abs(self.x2 - self.x1) >= abs(self.y2 - self.y1) else "v"


def detect_walls(
    binary: np.ndarray,
    *,
    min_length_px: int | None = None,
    min_thickness_px: int | None = None,
    max_thickness_px: int | None = None,
) -> list[DetectedWall]:
    h, w = binary.shape
    min_len = min_length_px or max(30, min(h, w) // 15)
    t_min = min_thickness_px or max(4, min(h, w) // 250)
    t_max = max_thickness_px or max(t_min * 6, min(h, w) // 25)

    walls: list[DetectedWall] = []
    for orientation, kernel in (
        ("h", cv2.getStructuringElement(cv2.MORPH_RECT, (min_len, t_min))),
        ("v", cv2.getStructuringElement(cv2.MORPH_RECT, (t_min, min_len))),
    ):
        opened = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
        n, _, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
        for i in range(1, n):
            x, y, cw, ch, area = stats[i]
            length, thick = (cw, ch) if orientation == "h" else (ch, cw)
            if length < min_len or thick > t_max or thick < t_min:
                continue
            fill = float(area) / float(cw * ch)  # 1.0 for a perfect rectangle
            if fill < 0.6:
                continue
            conf = float(min(1.0, 0.5 + 0.5 * fill))
            if orientation == "h":
                cy = y + ch / 2.0
                walls.append(DetectedWall(x, cy, x + cw, cy, float(ch), conf))
            else:
                cx = x + cw / 2.0
                walls.append(DetectedWall(cx, y, cx, y + ch, float(cw), conf))
    walls = _drop_thin_strokes(walls)
    walls.sort(key=lambda s: (s.orientation, round(s.y1), round(s.x1)))
    return walls


def _drop_thin_strokes(walls: list[DetectedWall], ratio: float = 0.4) -> list[DetectedWall]:
    """Remove strokes much thinner than the dominant wall thickness (dimension lines, leaders).

    The reference is the length-weighted 75th percentile of stroke thickness, so a few thin
    lines cannot drag it down. Limitation: plans that draw interior walls thinner than
    ``ratio`` x exterior walls will lose those walls (documented in AI_PIPELINE.md).
    """
    if not walls:
        return walls
    ordered = sorted(walls, key=lambda w: w.thickness_px)
    total = sum(w.length_px for w in ordered)
    acc, ref = 0.0, ordered[-1].thickness_px
    for w in ordered:
        acc += w.length_px
        if acc >= 0.75 * total:
            ref = w.thickness_px
            break
    return [w for w in walls if w.thickness_px >= ratio * ref]


# --------------------------------------------------------------------------- evaluation


def evaluate_walls(
    predicted: list[DetectedWall],
    truth: list[DetectedWall],
    *,
    center_tol_px: float = 8.0,
    min_overlap_ratio: float = 0.6,
) -> dict[str, float]:
    """Precision/recall/F1 of wall detection against manually verified ground truth.

    A prediction matches a truth wall if both are the same orientation, their centre-lines are
    within ``center_tol_px`` and their 1-D extents overlap by at least ``min_overlap_ratio`` of
    the shorter one. Each truth wall can be matched once.
    """
    used: set[int] = set()
    tp = 0
    for p in predicted:
        for ti, t in enumerate(truth):
            if ti in used or p.orientation != t.orientation:
                continue
            if p.orientation == "h":
                off = abs(p.y1 - t.y1)
                a0, a1, b0, b1 = min(p.x1, p.x2), max(p.x1, p.x2), min(t.x1, t.x2), max(t.x1, t.x2)
            else:
                off = abs(p.x1 - t.x1)
                a0, a1, b0, b1 = min(p.y1, p.y2), max(p.y1, p.y2), min(t.y1, t.y2), max(t.y1, t.y2)
            overlap = max(0.0, min(a1, b1) - max(a0, b0))
            if off <= center_tol_px and overlap >= min_overlap_ratio * min(a1 - a0, b1 - b0):
                used.add(ti)
                tp += 1
                break
    fp, fn = len(predicted) - tp, len(truth) - tp
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}
