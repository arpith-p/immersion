"""Synthetic floor-plan generator used ONLY by tests/fixtures (never by production code).

Draws a clean, axis-aligned residential layout with known ground truth so detector and
geometry accuracy can be measured exactly.
"""

from __future__ import annotations

import cv2
import numpy as np

from ai_engine.baseline_detector import DetectedWall

PX_PER_M = 100.0
WALL_PX = 14


def two_room_plan(*, door_gap: bool = True, noise: bool = False, skew_deg: float = 0.0):
    """10 m x 6 m outer rectangle split by an interior wall at x=6 m, with a 0.9 m door gap in
    the interior wall. Returns (bgr_image, ground_truth_walls, pixels_per_meter)."""
    w_px, h_px = 1300, 860
    img = np.full((h_px, w_px, 3), 255, np.uint8)
    ox, oy = 150, 130                                   # plan origin in image
    x0, x1, x2 = ox, ox + 600, ox + 1000                # left, partition, right
    y0, y1 = oy, oy + 600                               # top, bottom
    t = WALL_PX
    h = t // 2

    def rect(xa, ya, xb, yb):
        cv2.rectangle(img, (int(xa), int(ya)), (int(xb), int(yb)), (0, 0, 0), -1)

    truth: list[DetectedWall] = []

    def hwall(xa, xb, y):
        rect(xa - h, y - h, xb + h, y + h)
        truth.append(DetectedWall(xa, y, xb, y, t, 1.0))

    def vwall(x, ya, yb):
        rect(x - h, ya - h, x + h, yb + h)
        truth.append(DetectedWall(x, ya, x, yb, t, 1.0))

    hwall(x0, x2, y0)
    hwall(x0, x2, y1)
    vwall(x0, y0, y1)
    vwall(x2, y0, y1)
    if door_gap:
        gap0, gap1 = oy + 200, oy + 290                 # 0.9 m door
        vwall(x1, y0, gap0 - h)       # wall pieces' caps end exactly at the 0.9 m clear gap
        vwall(x1, gap1 + h, y1)
    else:
        vwall(x1, y0, y1)

    # Distractors a real plan contains: thin dimension line + tick marks + text.
    cv2.line(img, (x0, y1 + 70), (x2, y1 + 70), (0, 0, 0), 2)
    cv2.line(img, (x0, y1 + 60), (x0, y1 + 80), (0, 0, 0), 2)
    cv2.line(img, (x2, y1 + 60), (x2, y1 + 80), (0, 0, 0), 2)
    cv2.putText(img, "10.00 m", (x0 + 420, y1 + 60), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    cv2.putText(img, "LIVING", (x0 + 200, y0 + 300), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)

    if noise:
        rng = np.random.default_rng(7)
        mask = rng.random(img.shape[:2]) < 0.002
        img[mask] = 0
    if skew_deg:
        m = cv2.getRotationMatrix2D((w_px / 2, h_px / 2), skew_deg, 1.0)
        img = cv2.warpAffine(img, m, (w_px, h_px), borderValue=(255, 255, 255))
    return img, truth, PX_PER_M


def encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()
