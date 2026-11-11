from __future__ import annotations

from pathlib import Path

from .base import Adapter
from .languages import ALL

BY_NAME = {a.name: a for a in ALL}


def detect(src: Path) -> list[tuple[Adapter, int]]:
    scored = [(a, a.detect(src)) for a in ALL]
    return sorted([s for s in scored if s[1] > 0], key=lambda s: -s[1])


def resolve(src: Path, name: str) -> Adapter:
    if name != "auto":
        try:
            return BY_NAME[name]
        except KeyError:
            raise ValueError(f"adapter desconhecido: {name} (disponíveis: {', '.join(BY_NAME)})") from None
    found = detect(src)
    if not found:
        raise ValueError(f"nenhum adapter reconheceu {src}; defina app.adapter no malote.toml")
    return found[0][0]
