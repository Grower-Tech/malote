from __future__ import annotations

import json
import os
from pathlib import Path

from .. import podman
from ..manifest import Manifest

IMAGE = "docker.io/goreleaser/nfpm:v2.41.1"

FILENAMES = {
    "deb": "{n}_{v}-1_amd64.deb",
    "rpm": "{n}-{v}-1.x86_64.rpm",
    "archlinux": "{n}-{v}-1-x86_64.pkg.tar.zst",
    "apk": "{n}-{v}-r1.x86_64.apk",
}


def file_mode(p: Path, posix: bool = os.name == "posix") -> int:
    if posix:
        return p.stat().st_mode & 0o777
    # NTFS não guarda o bit de execução: decide pelo conteúdo
    with p.open("rb") as f:
        head = f.read(4)
    return 0o755 if head == b"\x7fELF" or head[:2] == b"#!" else 0o644


def contents(stage: Path, mount: str = "/stage") -> list[dict]:
    entries = []
    for root, dirs, files in os.walk(stage):
        for name in sorted(dirs + files):
            p = Path(root) / name
            dst = "/" + p.relative_to(stage).as_posix()
            if p.is_symlink():
                entries.append({"src": os.readlink(p), "dst": dst, "type": "symlink"})
            elif p.is_file():
                entries.append({"src": f"{mount}{dst}", "dst": dst, "file_info": {"mode": file_mode(p)}})
    return sorted(entries, key=lambda e: e["dst"])


def config(m: Manifest, stage: Path, depends: dict[str, list[str]]) -> dict:
    a = m.app
    return {
        "name": a.name,
        "arch": "amd64",
        "platform": "linux",
        "version": a.version,
        "release": "1",
        "maintainer": a.maintainer,
        "description": a.description or a.summary,
        "homepage": a.homepage,
        "license": a.license,
        "contents": contents(stage),
        "overrides": {fmt: {"depends": deps} for fmt, deps in depends.items()},
    }


def package(m: Manifest, stage: Path, work: Path, dist: Path, fmt: str, depends: dict[str, list[str]]) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    dist.mkdir(parents=True, exist_ok=True)
    # JSON é YAML válido; evita depender de pyyaml
    (work / "nfpm.yaml").write_text(json.dumps(config(m, stage, depends), indent=2), encoding="utf-8", newline="\n")
    out = FILENAMES[fmt].format(n=m.app.name, v=m.app.version)
    r = podman.run_oneshot(
        IMAGE,
        ["package", "--config", "/work/nfpm.yaml", "--packager", fmt, "--target", f"/dist/{out}"],
        volumes={stage: "/stage:ro", work: "/work:ro", dist: "/dist"},
    )
    if not r.ok:
        raise podman.PodmanError(f"nfpm ({fmt}) falhou:\n{r.output}")
    return dist / out
