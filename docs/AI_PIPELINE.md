# AI / CV pipeline
**Preprocessing** (`ai_engine/preprocessing.py`): PDF first page @200 dpi → long side 2400 px → median denoise →
Otsu/adaptive threshold → Hough-based deskew → ink bounding box → long-stroke mask. Original is never modified.

**Detection baseline** (`baseline_detector.py`): morphological opening with long rectangular kernels → connected
components → wall centre-lines; strokes < 40% of dominant thickness dropped. **Not machine learning.**
Measured on synthetic plans (regression-guarded in tests): precision ≥ 0.9, recall ≥ 0.9.
These numbers say nothing about real drawings.

**Not yet done (0.6 / 1.1):** evaluate pretrained CubiCasa5K / RPLAN models, YOLO symbol detection for doors,
windows and stairs, PaddleOCR for room labels and dimension strings, real-plan ground-truth set.

**Dataset licence notes (verify before use):** CubiCasa5K is CC BY-NC 4.0 (non-commercial; unsuitable for
training a commercial model without permission). RPLAN and Structured3D are distributed under
research/non-commercial terms. A commercial product needs licensed or self-collected data.
