from __future__ import annotations

import shlex
from importlib import resources
from pathlib import Path

from ..manifest import Manifest


class Adapter:
    name: str = ""
    builder: str = ""  # nome do Containerfile em images/builders
    markers: dict[str, int] = {}  # glob -> pontuação
    caches: dict[str, str] = {}  # volume nomeado -> caminho no contêiner

    def detect(self, src: Path) -> int:
        return max((score for pattern, score in self.markers.items() if any(src.glob(pattern))), default=0)

    def containerfile(self) -> str:
        return resources.files("malote.images.builders").joinpath(f"{self.builder}.Containerfile").read_text(encoding="utf-8")

    def build_script(self, m: Manifest) -> str:
        raise NotImplementedError


def launcher(m: Manifest, rel: str) -> str:
    """/usr/bin/<exe> que chama o app instalado em /usr/lib/<name>/<rel>."""
    target = f"/usr/lib/{m.app.name}/{rel}"
    body = f'#!/bin/sh\nexec {shlex.quote(target)} "$@"\n'
    return (
        'mkdir -p "$DESTDIR/usr/bin"\n'
        f'printf %s {shlex.quote(body)} > "$DESTDIR/usr/bin/{m.app.exe}"\n'
        f'chmod 755 "$DESTDIR/usr/bin/{m.app.exe}"\n'
    )
