"""On-device vision (ADR 0002): webcam frames -> pose -> presence label. Frames stay in RAM.

Pipeline: FrameSource -> PoseEstimator -> classify() -> PresenceFilter -> Hub.set_presence.
The camera and model adapters are pluggable; the model is chosen by ADR after benchmarking
on the Pi 4 (see README checklist, section 4).
"""
