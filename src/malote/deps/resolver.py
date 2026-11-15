from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import podman
from ..manifest import Manifest
from ..targets.registry import Target

CACHE = Path.home() / ".cache/malote/sonames.json"


@dataclass
class Resolution:
    depends: dict[str, list[str]] = field(default_factory=dict)  # formato -> depends
    unresolved: dict[str, list[str]] = field(default_factory=dict)  # alvo -> sonames


def soname_dep(fmt: str, soname: str) -> str | None:
    """Formatos que aceitam o soname direto como dependência (o gerenciador acha o pacote sozinho)."""
    if fmt == "rpm":
        return f"{soname}()(64bit)"
    if fmt == "apk":
        return f"so:{soname}"
    return None


def pick_package(fmt: str, output: str) -> str | None:
    names = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith(("E:", "error", "warning")):
            continue
        name = line.split()[0].split("/")[-1]
        if not re.search(r"-(dev|dbg|doc)$", name):
            names.append(name)
    return min(names, key=len) if names else None


def _load_cache() -> dict[str, str | None]:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(cache: dict[str, str | None]) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=1, sort_keys=True), encoding="utf-8", newline="\n")


def query_target(target: Target, image: str, sonames: set[str]) -> dict[str, str | None]:
    cache = _load_cache()
    out: dict[str, str | None] = {}
    missing = sorted(s for s in sonames if f"{target.name}:{s}" not in cache)
    if missing:
        with podman.Container(image, f"malote-deps-{target.name}") as c:
            for so in missing:
                cmd = target.family.resolve.format(soname=so, soname_re=re.escape(so))
                cache[f"{target.name}:{so}"] = pick_package(target.format, c.exec(cmd, timeout=120).stdout)
        _save_cache(cache)
    for so in sonames:
        out[so] = cache[f"{target.name}:{so}"]
    return out


def resolve(m: Manifest, sonames: set[str], targets: list[Target], images: dict[str, str]) -> Resolution:
    res = Resolution()
    formats = {t.format for t in targets}
    for fmt in sorted(formats):
        override = m.deps.overrides.get(fmt)
        wanted = sonames - set(override.ignore if override else [])
        deps: list[str] = []
        if m.deps.auto:
            direct = [soname_dep(fmt, s) for s in sorted(wanted)]
            if all(direct):
                deps = direct
            else:
                # um .deb serve várias distros: nomes que mudam entre elas viram alternativa "a | b"
                per_so: dict[str, list[str]] = {s: [] for s in wanted}
                for t in (t for t in targets if t.format == fmt):
                    for so, pkg in query_target(t, images[t.name], wanted).items():
                        if pkg is None:
                            res.unresolved.setdefault(t.name, []).append(so)
                        elif pkg not in per_so[so]:
                            per_so[so].append(pkg)
                deps = sorted({" | ".join(p) for p in per_so.values() if p})
        if override:
            deps += [e for e in override.extra if e not in deps]
        res.depends[fmt] = deps
    return res
