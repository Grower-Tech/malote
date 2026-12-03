from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from ..manifest import Manifest
from ..targets.registry import Target

Log = Callable[[str], None]


@dataclass
class Step:
    name: str
    status: str  # ok | fail | skip
    log: str = ""
    seconds: float = 0.0


@dataclass
class Shot:
    locale: str
    screen: str
    file: str
    visual: dict | None = None

    @property
    def key(self) -> tuple[str, str]:
        return self.locale, self.screen


@dataclass
class TargetResult:
    target: str
    package: str | None
    steps: list[Step] = field(default_factory=list)
    screenshot: str | None = None  # primeira captura (tela inicial no locale padrão)
    visual: dict | None = None  # pior comparação entre as capturas
    platform: str = "linux"
    screens: list[Shot] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.steps) and all(s.status != "fail" for s in self.steps)

    def to_dict(self) -> dict:
        return asdict(self) | {"ok": self.ok}


class StepRecorder:
    def __init__(self, result: TargetResult):
        self.result = result

    def run(self, name: str, fn: Callable[[], tuple[str, str]]) -> bool:
        t0 = time.monotonic()
        try:
            status, log = fn()
        except Exception as e:  # um passo quebrado não pode derrubar a matriz inteira
            status, log = "fail", f"{type(e).__name__}: {e}"
        self.result.steps.append(Step(name, status, log.strip(), round(time.monotonic() - t0, 2)))
        return status != "fail"

    def skip(self, *names: str, reason: str) -> None:
        for n in names:
            self.result.steps.append(Step(n, "skip", reason))


class Runner(ABC):
    name: str = ""

    @abstractmethod
    def prepare(self, targets: list[Target], parallel: int, log: Log, verbose: bool) -> dict[str, str]:
        """Deixa os alvos prontos para teste. Devolve {alvo: log} dos que não deu para preparar."""

    @abstractmethod
    def run(self, target: Target, pkg: Path, m: Manifest, launch_cmd: str, shots: Path) -> TargetResult:
        ...
