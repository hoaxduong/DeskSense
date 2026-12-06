"""MoveNet SinglePose Lightning (int8 TFLite) on LiteRT (ADR 0008). Needs the `vision` extra.

The frame is letterboxed to a square (no distortion), resized to 192x192, and keypoints are
mapped back to coordinates normalised to the original frame.
SinglePose always returns one skeleton: when nobody is there its keypoint scores are low,
which `classify()` turns into AWAY. It cannot see a second person (known limitation).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from ai_edge_litert.interpreter import Interpreter

from desksense.vision.pose import Frame, Keypoint, Pose

INPUT_SIZE = 192
TOP_K = 5  # pose score = mean of the K most confident keypoints (desk view hides the legs)


@dataclass(frozen=True, slots=True)
class Letterbox:
    width: int
    height: int

    @property
    def side(self) -> int:
        return max(self.width, self.height)

    @property
    def pad_x(self) -> int:
        return (self.side - self.width) // 2

    @property
    def pad_y(self) -> int:
        return (self.side - self.height) // 2

    def to_frame(self, x: float, y: float) -> tuple[float, float]:
        """Square-normalised model coords -> frame-normalised coords."""
        return (
            (x * self.side - self.pad_x) / self.width,
            (y * self.side - self.pad_y) / self.height,
        )


def decode(raw: list[list[float]], box: Letterbox) -> Pose:
    """MoveNet output rows are (y, x, score) per COCO-17 keypoint."""
    kps = []
    for y, x, score in raw:
        fx, fy = box.to_frame(x, y)
        kps.append(Keypoint(fx, fy, float(score)))
    top = sorted((k.score for k in kps), reverse=True)[:TOP_K]
    return Pose(tuple(kps), sum(top) / len(top))


class MoveNetEstimator:
    def __init__(self, model_path: Path, num_threads: int = 2) -> None:
        self.interpreter = Interpreter(model_path=str(model_path), num_threads=num_threads)
        self.interpreter.allocate_tensors()
        self._input = self.interpreter.get_input_details()[0]
        self._output = self.interpreter.get_output_details()[0]

    def estimate(self, frame: Frame) -> list[Pose]:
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
        rgb = cv2.cvtColor(cv2.resize(square, (INPUT_SIZE, INPUT_SIZE)), cv2.COLOR_BGR2RGB)
        tensor = np.expand_dims(rgb, 0).astype(self._input["dtype"])
        self.interpreter.set_tensor(self._input["index"], tensor)
        self.interpreter.invoke()
        out = self.interpreter.get_tensor(self._output["index"])  # [1, 1, 17, 3]
        return [decode(out[0][0].tolist(), box)]
