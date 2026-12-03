from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import podman
from ..manifest import Manifest
from ..targets.registry import Target
from .runtime import RuntimeLib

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
        if not re.search(r"-(dev|devel|dbg|debuginfo|doc|32bit)$", name):
            names.append(name)
    return min(names, key=len) if names else None


def alternatives(fmt: str, pkgs: list[str]) -> str:
    """Um pacote serve várias distros: nomes que mudam entre elas viram alternativa."""
    if fmt == "rpm" and len(pkgs) > 1:
        return "(" + " or ".join(pkgs) + ")"  # dependência rica, rpm >= 4.13
    return " | ".join(pkgs)


def _load_cache() -> dict[str, str | None]:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(cache: dict[str, str | None]) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=1, sort_keys=True), encoding="utf-8", newline="\n")


def query_target(target: Target, image: str, queries: dict[str, str | None]) -> dict[str, str | None]:
    """queries: chave -> comando que lista pacotes; None quando a família não sabe consultar."""
    cache = _load_cache()
    missing = sorted(k for k, cmd in queries.items() if cmd and f"{target.name}:{k}" not in cache)
    if missing:
        with podman.Container(image, f"malote-deps-{target.name}") as c:
            for key in missing:
                cache[f"{target.name}:{key}"] = pick_package(target.format, c.exec(queries[key], timeout=120).stdout)
        _save_cache(cache)
    return {k: cache.get(f"{target.name}:{k}") if cmd else None for k, cmd in queries.items()}


def _queries(target: Target, sonames: list[str], libs: list[RuntimeLib]) -> dict[str, str | None]:
    fam = target.family
    out: dict[str, str | None] = {}
    for so in sonames:
        out[so] = fam.resolve.format(soname=so, soname_re=re.escape(so)) if fam.resolve else None
    for lib in libs:
        out[lib.key] = fam.resolve_pattern.format(regex=lib.regex, glob=lib.glob) if fam.resolve_pattern else None
    return out


def resolve(
    m: Manifest, sonames: set[str], targets: list[Target], images: dict[str, str],
    runtime: list[RuntimeLib] | tuple[RuntimeLib, ...] = (),
) -> Resolution:
    res = Resolution()
    for fmt in sorted({t.format for t in targets}):
        override = m.deps.overrides.get(fmt)
        ignore = m.deps.ignored(fmt)
        deps: list[str] = []
        if m.deps.auto:
            direct: list[str] = []
            ask_so: list[str] = []
            ask_lib: list[RuntimeLib] = []
            for so in sorted(sonames - ignore):
                dep = soname_dep(fmt, so)
                direct.append(dep) if dep else ask_so.append(so)
            for lib in runtime:
                if lib.name in ignore or lib.glob in ignore or (lib.literal and lib.glob in sonames):
                    continue
                dep = soname_dep(fmt, lib.glob) if lib.literal else None
                direct.append(dep) if dep else ask_lib.append(lib)

            asked = ask_so + [lib.key for lib in ask_lib]
            per_key: dict[str, list[str]] = {k: [] for k in asked}
            if asked:
                for t in (t for t in targets if t.format == fmt):
                    for key, pkg in query_target(t, images[t.name], _queries(t, ask_so, ask_lib)).items():
                        if pkg is None:
                            res.unresolved.setdefault(t.name, []).append(key)
                        elif pkg not in per_key[key]:
                            per_key[key].append(pkg)
            deps = direct + sorted({alternatives(fmt, p) for p in per_key.values() if p})
        if override:
            deps += [e for e in override.extra if e not in deps]
        res.depends[fmt] = deps
    return res
