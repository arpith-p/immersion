"""Floor-plan image preprocessing (v0.5).

The original drawing is never modified: every function returns new arrays, and callers store
processed outputs separately from the uploaded original.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import cv2
import numpy as np

logger = logging.getLogger("archvista.ai.preprocess")

TARGET_LONG_SIDE = 2400
PDF_RENDER_DPI = 200


class DrawingLoadError(ValueError):
    """The uploaded drawing could not be decoded."""


@dataclass
class PreprocessResult:
    original_size: tuple[int, int]            # (width, height) of decoded input
    scale_factor: float                       # normalized_px / original_px
    deskew_angle_deg: float                   # rotation applied (degrees, CCW positive)
    crop_box: tuple[int, int, int, int]       # (x, y, w, h) in *normalized* coordinates, pre-crop
    binary: np.ndarray                        # uint8 {0,255}, 255 = ink, cropped
    gray: np.ndarray                          # uint8 grayscale, cropped
    line_mask: np.ndarray                     # uint8 {0,255}, long straight strokes only
    line_segments: list[tuple[int, int, int, int]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def size(self) -> tuple[int, int]:
        h, w = self.binary.shape
        return (w, h)


# ----------------------------------------------------------------------------- loading


def load_drawing(data: bytes, content_type: str) -> np.ndarray:
    """Decode PNG/JPEG bytes or render the first page of a PDF into a BGR image."""
    if content_type == "application/pdf":
        return _render_pdf_first_page(data)
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise DrawingLoadError("Image could not be decoded")
    return img


def _render_pdf_first_page(data: bytes) -> np.ndarray:
    import pymupdf as fitz  # PyMuPDF

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # corrupt / encrypted PDFs
        raise DrawingLoadError(f"PDF could not be opened: {exc}") from exc
    try:
        if doc.page_count < 1:
            raise DrawingLoadError("PDF has no pages")
        zoom = PDF_RENDER_DPI / 72.0
        pix = doc[0].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        return cv2.cvtColor(img, cv2.COLOR_RGB2BGR) if pix.n == 3 else cv2.cvtColor(
            img, cv2.COLOR_GRAY2BGR
        )
    finally:
        doc.close()


# ------------------------------------------------------------------------ stage functions


def normalize_resolution(img: np.ndarray, target_long_side: int = TARGET_LONG_SIDE):
    """Scale so the long side equals ``target_long_side`` (area-averaging when shrinking)."""
    h, w = img.shape[:2]
    factor = target_long_side / max(h, w)
    if abs(factor - 1.0) < 1e-3:
        return img.copy(), 1.0
    interp = cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC
    out = cv2.resize(img, (round(w * factor), round(h * factor)), interpolation=interp)
    return out, factor


def to_gray(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img.copy()


def denoise(gray: np.ndarray) -> np.ndarray:
    """Remove salt-and-pepper speckle while preserving straight edges."""
    return cv2.medianBlur(gray, 3)


def threshold(gray: np.ndarray, method: str = "auto") -> np.ndarray:
    """Return an ink mask (255 = drawing ink). ``auto`` chooses adaptive for uneven lighting."""
    if method == "auto":
        bg = cv2.GaussianBlur(gray, (0, 0), sigmaX=max(gray.shape) / 20)
        method = "adaptive" if float(bg.std()) > 18.0 else "otsu"
    if method == "adaptive":
        block = (max(gray.shape) // 60) | 1
        return cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block, 12
        )
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    return binary


def estimate_skew(binary: np.ndarray, max_angle: float = 15.0) -> float:
    """Estimate the dominant near-orthogonal line angle (degrees, CCW) from Hough segments."""
    h, w = binary.shape
    min_len = max(30, min(h, w) // 6)
    segs = cv2.HoughLinesP(
        binary, 1, np.pi / 720, threshold=60, minLineLength=min_len, maxLineGap=10
    )
    if segs is None:
        return 0.0
    deviations: list[float] = []
    for x1, y1, x2, y2 in segs.reshape(-1, 4):
        ang = np.degrees(np.arctan2(-(y2 - y1), x2 - x1))  # image y is down -> flip
        dev = ((ang + 45.0) % 90.0) - 45.0                  # distance to nearest multiple of 90
        if abs(dev) <= max_angle:
            deviations.append(dev)
    return float(np.median(deviations)) if len(deviations) >= 3 else 0.0


def rotate(img: np.ndarray, angle_deg: float, border_value) -> np.ndarray:
    if abs(angle_deg) < 0.05:
        return img.copy()
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), -angle_deg, 1.0)
    return cv2.warpAffine(
        img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_value,
    )


def detect_drawing_boundary(binary: np.ndarray, margin: int = 20) -> tuple[int, int, int, int]:
    """Bounding box of the drawing's ink, ignoring isolated specks. Returns (x, y, w, h)."""
    closed = cv2.morphologyEx(
        binary, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25))
    )
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h_img, w_img = binary.shape
    if not contours:
        return (0, 0, w_img, h_img)
    min_area = 0.0005 * h_img * w_img
    boxes = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= min_area]
    if not boxes:
        return (0, 0, w_img, h_img)
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    x0, y0 = max(0, x0 - margin), max(0, y0 - margin)
    x1, y1 = min(w_img, x1 + margin), min(h_img, y1 + margin)
    return (x0, y0, x1 - x0, y1 - y0)


def extract_lines(
    binary: np.ndarray, min_length: int | None = None
) -> tuple[np.ndarray, list[tuple[int, int, int, int]]]:
    """Extract long straight strokes: morphological mask + Hough segment list."""
    h, w = binary.shape
    min_len = min_length or max(40, min(h, w) // 12)
    horiz = cv2.morphologyEx(
        binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (min_len, 1))
    )
    vert = cv2.morphologyEx(
        binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, min_len))
    )
    mask = cv2.bitwise_or(horiz, vert)
    segs = cv2.HoughLinesP(mask, 1, np.pi / 180, threshold=50, minLineLength=min_len, maxLineGap=8)
    segments = [tuple(int(v) for v in s) for s in segs.reshape(-1, 4)] if segs is not None else []
    return mask, segments


# --------------------------------------------------------------------------- orchestration


def preprocess(
    img: np.ndarray, *, deskew: bool = True, threshold_method: str = "auto"
) -> PreprocessResult:
    """Run the full preprocessing pipeline on a decoded BGR image."""
    warnings: list[str] = []
    h0, w0 = img.shape[:2]
    if min(h0, w0) < 300:
        warnings.append(f"Very low resolution input ({w0}x{h0}); recognition quality will suffer")

    norm, factor = normalize_resolution(img)
    gray = denoise(to_gray(norm))
    binary = threshold(gray, threshold_method)

    angle = 0.0
    if deskew:
        angle = estimate_skew(binary)
        if abs(angle) >= 0.05:
            gray = rotate(gray, angle, 255)
            binary = rotate(binary, angle, 0)
            binary = (binary > 127).astype(np.uint8) * 255
            logger.info("deskewed by %.2f deg", angle)

    box = detect_drawing_boundary(binary)
    x, y, w, h = box
    gray_c, binary_c = gray[y : y + h, x : x + w], binary[y : y + h, x : x + w]
    if binary_c.size == 0 or int(binary_c.sum()) == 0:
        warnings.append("No drawing content detected after preprocessing")

    mask, segments = extract_lines(binary_c)
    return PreprocessResult(
        original_size=(w0, h0),
        scale_factor=factor,
        deskew_angle_deg=angle,
        crop_box=box,
        binary=binary_c,
        gray=gray_c,
        line_mask=mask,
        line_segments=segments,
        warnings=warnings,
    )


def render_preview(result: PreprocessResult) -> bytes:
    """PNG preview: grayscale drawing with detected long strokes overlaid in colour."""
    base = cv2.cvtColor(result.gray, cv2.COLOR_GRAY2BGR)
    overlay = base.copy()
    overlay[result.line_mask > 0] = (0, 90, 220)
    out = cv2.addWeighted(base, 0.55, overlay, 0.45, 0)
    ok, buf = cv2.imencode(".png", out)
    if not ok:
        raise RuntimeError("PNG encoding failed")
    return buf.tobytes()
