from __future__ import annotations

from .base import Runner, Shot, Step, StepRecorder, TargetResult
from .podman import PodmanRunner

RUNNERS: dict[str, type[Runner]] = {"podman": PodmanRunner}

__all__ = ["RUNNERS", "PodmanRunner", "Runner", "Shot", "Step", "StepRecorder", "TargetResult"]
