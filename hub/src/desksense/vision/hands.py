"""Hand detector: MediaPipe palm detection (lite, 192x192) run directly on LiteRT (no
mediapipe package needed; it has no wheel for Python 3.13 / aarch64). Needs the `vision` extra.

Why: when drinking close to the camera the cup hides the face, MoveNet loses the wrists and
the cup is often seen end-on, which object detectors do not recognise. A palm in front of the
mouth is visible and well detected (0.7-0.85 in tests on the Pi).

SSD decoding follows MediaPipe's palm_detection graph: 2016 anchors (24x24x2 at stride 8,
12x12x6 at stride 16), fixed anchor size, offsets in input pixels, sigmoid scores, input in
[0, 1], letterboxed square.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from ai_edge_litert.interpreter import Interpreter

from desksense.vision.movenet import Letterbox
from desksense.vision.pose import Detection, Frame

SIZE = 192


def make_anchors() -> np.ndarray:
    out = []
    for stride, per_cell in ((8, 2), (16, 6)):
        n = SIZE // stride
        for y in range(n):
            for x in range(n):
                out.extend([((x + 0.5) / n, (y + 0.5) / n)] * per_cell)
    return np.array(out, np.float32)


ANCHORS = make_anchors()


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def decode(
    raw: np.ndarray, logits: np.ndarray, box: Letterbox, min_score: float, max_hands: int = 2
) -> list[Detection]:
    """raw: [2016, 18] (cx, cy, w, h, 7 keypoints); logits: [2016]. Boxes -> frame coords."""
    scores = 1 / (1 + np.exp(-np.clip(logits, -80, 80)))
    out: list[Detection] = []
    for i in np.argsort(-scores):
        score = float(scores[i])
        if score < min_score or len(out) >= max_hands:
            break
        cx = raw[i, 0] / SIZE + ANCHORS[i, 0]
        cy = raw[i, 1] / SIZE + ANCHORS[i, 1]
        w, h = raw[i, 2] / SIZE, raw[i, 3] / SIZE
        x0, y0 = box.to_frame(float(cx - w / 2), float(cy - h / 2))
        x1, y1 = box.to_frame(float(cx + w / 2), float(cy + h / 2))
        cand = (x0, y0, x1, y1)
        if all(_iou(cand, d.box) < 0.3 for d in out):  # non-maximum suppression
            out.append(Detection("hand", score, cand))
    return out


class PalmDetector:
    def __init__(self, model_path: Path, num_threads: int = 2, min_score: float = 0.6) -> None:
        self.min_score = min_score
        self.interpreter = Interpreter(model_path=str(model_path), num_threads=num_threads)
        self.interpreter.allocate_tensors()
        self._input = self.interpreter.get_input_details()[0]["index"]
        outs = {d["name"]: d["index"] for d in self.interpreter.get_output_details()}
        self._boxes, self._scores = outs["Identity"], outs["Identity_1"]

    def detect(self, frame: Frame) -> list[Detection]:
        img = frame.pixels
        h, w = img.shape[:2]
        box = Letterbox(w, h)
        square = cv2.copyMakeBorder(
            img,
            box.pad_y,
            box.side - h - box.pad_y,
            box.pad_x,
            box.side - w - box.pad_x,
            cv2.BORDER_CONSTANT,
            value=(0, 0, 0),
        )
        rgb = cv2.cvtColor(cv2.resize(square, (SIZE, SIZE)), cv2.COLOR_BGR2RGB)
        self.interpreter.set_tensor(self._input, (rgb.astype(np.float32) / 255.0)[None])
        self.interpreter.invoke()
        raw = self.interpreter.get_tensor(self._boxes)[0]
        logits = self.interpreter.get_tensor(self._scores)[0][:, 0]
        return decode(raw, logits, box, self.min_score)
