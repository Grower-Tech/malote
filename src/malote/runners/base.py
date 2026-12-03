from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from ..manifest import Manifest
from ..targets.registry import Target

Log = Callable[[str], None]

# erros de rede/espelho: o alvo não foi testado, não é falha do app
NETWORK_ERROR = re.compile(
    r"Could not resolve host|Temporary failure (in name resolution|resolving)|Name or service not known"
    r"|Network is unreachable|Connection (timed out|refused|reset)|Operation timed out|i/o timeout"
    r"|TLS handshake timeout|Failed to fetch|Failed to download|failed retrieving file|Curl error"
    r"|Cannot download|Download (\(curl\) )?error|Could not connect to|50[234] (Service Unavailable|Bad Gateway)"
    r"|Hash Sum mismatch|Mirror sync in progress",
    re.IGNORECASE,
)


def is_network_error(log: str) -> bool:
    return bool(NETWORK_ERROR.search(log))


def retry_network(
    fn: Callable[[], tuple[bool, str]], attempts: int = 3, wait: float = 15, sleep: Callable[[float], None] = time.sleep,
) -> tuple[str, str]:
    """Roda fn -> (ok, log) de novo só quando falha por rede. Devolve (ok | fail | infra, log)."""
    notes: list[str] = []
    for i in range(attempts):
        ok, log = fn()
        if ok:
            return "ok", "\n".join([*notes, log])
        if not is_network_error(log):
            return "fail", "\n".join([*notes, log])
        if i < attempts - 1:
            delay = wait * (i + 1)
            notes.append(f"[erro de rede na tentativa {i + 1}/{attempts}; tentando de novo em {delay:g}s]")
            sleep(delay)
    notes.append(f"[erro de rede nas {attempts} tentativas: problema de infraestrutura, não do app]")
    return "infra", "\n".join([*notes, log])


@dataclass
class Step:
    name: str
    status: str  # ok | fail | infra | skip
    log: str = ""
    seconds: float = 0.0


@dataclass
class Shot:
    locale: str
    screen: str
    file: str
    visual: dict | None = None
    display: str = "x11"

    @property
    def key(self) -> tuple[str, str, str]:
        return self.display, self.locale, self.screen


@dataclass
class Freeze:
    """App que parou de responder ao _NET_WM_PING antes de uma captura."""
    display: str
    locale: str
    screen: str
    stack: str  # pilha das threads (dotnet-stack, eu-stack ou gdb)


@dataclass
class RunContext:
    launch_cmd: str
    shots: Path
    project: Path | None = None
    dotnet: bool = False  # app .NET: a pilha de congelamento usa o dotnet-stack


@dataclass
class TargetResult:
    target: str
    package: str | None
    steps: list[Step] = field(default_factory=list)
    screenshot: str | None = None  # primeira captura (tela inicial no locale padrão)
    visual: dict | None = None  # pior comparação entre as capturas
    platform: str = "linux"
    screens: list[Shot] = field(default_factory=list)

    fonts: dict[str, str] = field(default_factory=dict)  # família -> fonte escolhida pelo fc-match
    print: dict | None = None  # {"pdf", "page", "pages", "bytes"} do passo de impressão
    freezes: list[Freeze] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.steps) and all(s.status not in ("fail", "infra") for s in self.steps)

    @property
    def infra(self) -> bool:
        return any(s.status == "infra" for s in self.steps)

    def to_dict(self) -> dict:
        return asdict(self) | {"ok": self.ok, "infra": self.infra}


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
        return status not in ("fail", "infra")

    def skip(self, *names: str, reason: str) -> None:
        for n in names:
            self.result.steps.append(Step(n, "skip", reason))


class Runner(ABC):
    name: str = ""

    @abstractmethod
    def prepare(self, targets: list[Target], parallel: int, log: Log, verbose: bool) -> dict[str, Step]:
        """Deixa os alvos prontos para teste. Devolve {alvo: passo "imagem" com fail ou infra} dos que falharam."""

    @abstractmethod
    def run(self, target: Target, pkg: Path, m: Manifest, ctx: RunContext) -> TargetResult:
        ...
