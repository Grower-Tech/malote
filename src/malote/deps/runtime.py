"""Bibliotecas que runtimes carregam com dlopen e por isso não aparecem no DT_NEEDED."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RuntimeLib:
    name: str  # usado em deps.overrides.<formato>.ignore para desligar
    regex: str  # soname (regex POSIX estendida, também válida em Python)
    glob: str  # o mesmo soname como glob, para consultas rpm
    runtime: str
    why: str

    @property
    def key(self) -> str:
        return f"{self.name} ({self.glob})"

    @property
    def literal(self) -> bool:
        """Soname fixo: rpm/apk podem declarar direto, sem consultar o repositório."""
        return not any(c in self.glob for c in "*?[")


# o soname do ICU muda a cada versão (libicuuc.so.72, .74, ...), por isso padrão e não nome
ICU = RuntimeLib("icu", r"libicuuc\.so\.[0-9]+", "libicuuc.so.*", "dotnet",
                 "globalização do .NET (sem ela o app aborta ao iniciar)")
OPENSSL = RuntimeLib("openssl", r"libssl\.so\.3", "libssl.so.3", "dotnet",
                     "System.Security.Cryptography e HTTPS do .NET")


def _dotnet_runtime_config(stage: Path) -> dict:
    props: dict = {}
    for f in stage.rglob("*.runtimeconfig.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        props |= (data.get("runtimeOptions") or {}).get("configProperties") or {}
    return props


def _bundled(stage: Path, lib: RuntimeLib) -> bool:
    pattern = re.compile(lib.regex)
    return any(pattern.fullmatch(p.name) for p in stage.rglob("*.so*"))


def detect(stage: Path) -> list[RuntimeLib]:
    libs: list[RuntimeLib] = []
    if any(stage.rglob("libcoreclr.so")):  # .NET self-contained
        props = _dotnet_runtime_config(stage)
        invariant = props.get("System.Globalization.Invariant") is True
        app_local = bool(props.get("System.Globalization.AppLocalIcu"))
        if not invariant and not app_local:
            libs.append(ICU)
        libs.append(OPENSSL)
    return [lib for lib in libs if not _bundled(stage, lib)]
