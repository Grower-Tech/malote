from __future__ import annotations

from .base import Freeze, RunContext, Runner, Shot, Step, StepRecorder, TargetResult
from .podman import PodmanRunner

RUNNERS: dict[str, type[Runner]] = {"podman": PodmanRunner}

__all__ = ["RUNNERS", "Freeze", "PodmanRunner", "RunContext", "Runner", "Shot", "Step", "StepRecorder", "TargetResult"]
