"""Object detector: EfficientDet-Lite0 (COCO, int8-friendly uint8 input) on LiteRT. Needs the
`vision` extra. Used only to confirm drinking (cup / bottle / glass at the mouth), and only
run on frames where a hand is already near the mouth, so it costs nothing the rest of the time.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import cv2
import numpy as np
from ai_edge_litert.interpreter import Interpreter

from desksense.vision.actions import CONTAINERS
from desksense.vision.pose import Detection, Frame


def load_labels(model_path: Path) -> list[str]:
    """The TFLite file embeds its label map (a zip appended to the flatbuffer)."""
    with zipfile.ZipFile(model_path) as z:
        return z.read("labelmap.txt").decode().splitlines()


class EfficientDetDetector:
    def __init__(
        self,
        model_path: Path,
        num_threads: int = 2,
        min_score: float = 0.25,
        labels_of_interest: frozenset[str] = CONTAINERS,
    ) -> None:
        self.labels = load_labels(model_path)
        self.min_score = min_score
        self.wanted = labels_of_interest
        self.interpreter = Interpreter(model_path=str(model_path), num_threads=num_threads)
        self.interpreter.allocate_tensors()
        inp = self.interpreter.get_input_details()[0]
        self._input, self._size = inp, (int(inp["shape"][2]), int(inp["shape"][1]))
        # Output order of the TF Hub export: boxes, classes, scores, count.
        outs = {d["name"]: d["index"] for d in self.interpreter.get_output_details()}
        self._boxes = outs["StatefulPartitionedCall:3"]
        self._classes = outs["StatefulPartitionedCall:2"]
        self._scores = outs["StatefulPartitionedCall:1"]

    def detect(self, frame: Frame) -> list[Detection]:
        rgb = cv2.cvtColor(cv2.resize(frame.pixels, self._size), cv2.COLOR_BGR2RGB)
        self.interpreter.set_tensor(self._input["index"], np.expand_dims(rgb, 0))
        self.interpreter.invoke()
        boxes = self.interpreter.get_tensor(self._boxes)[0]
        classes = self.interpreter.get_tensor(self._classes)[0]
        scores = self.interpreter.get_tensor(self._scores)[0]
        out = []
        for (y0, x0, y1, x1), cls, score in zip(boxes, classes, scores, strict=True):
            label = self.labels[int(cls)] if 0 <= int(cls) < len(self.labels) else "?"
            if score >= self.min_score and label in self.wanted:
                out.append(
                    Detection(label, float(score), (float(x0), float(y0), float(x1), float(y1)))
                )
        return out
