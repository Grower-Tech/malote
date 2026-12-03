from __future__ import annotations

import re
import shutil
from fnmatch import fnmatch
from pathlib import Path

from ..manifest import Manifest

LAUNCHER = '#!/bin/sh\nexec "/usr/lib/{name}/{exe}" "$@"\n'
EXEC_RE = re.compile(r'\s*("(?:[^"\\]|\\.)*"|\S+)(.*)', re.DOTALL)


def _excluder(src: Path, patterns: list[str], root_extra: set[str] = frozenset()):
    """ignore= do copytree: globs relativos ao prebuilt; sem '/', valem para o nome em qualquer pasta."""
    def ignore(dirpath: str, names: list[str]) -> set[str]:
        rel_dir = Path(dirpath).relative_to(src).as_posix()
        out = set()
        for n in names:
            rel = n if rel_dir == "." else f"{rel_dir}/{n}"
            if any(fnmatch(rel, p) or ("/" not in p and fnmatch(n, p)) for p in patterns):
                out.add(n)
            elif rel_dir == "." and n in root_extra:
                out.add(n)
        return out
    return ignore


def _installed(src: Path, value: str, m: Manifest, prefer_launcher: bool) -> str | None:
    """Caminho instalado de um programa/arquivo citado no .desktop do projeto; None se não é do bundle."""
    base = Path(value.strip('"')).name
    if prefer_launcher and base == m.app.exe:
        return m.app.exe
    if base and (src / base).exists():
        return f"/usr/lib/{m.app.name}/{base}"
    return None


def _quote(path: str) -> str:
    return f'"{path}"' if " " in path else path


def adapt_desktop(text: str, src: Path, m: Manifest) -> str:
    """Ajusta Exec/TryExec/Icon/Path de um .desktop que apontava para o bundle fora do pacote."""
    lines = []
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("Exec", "TryExec"):
            match = EXEC_RE.match(value)
            if match and (new := _installed(src, match[1], m, prefer_launcher=True)):
                line = f"{key}={_quote(new)}{match[2] if key == 'Exec' else ''}"
        elif sep and key == "Icon" and ("/" in value or Path(value).suffix):
            # nome de tema (sem caminho nem extensão) fica como está
            if new := _installed(src, value, m, prefer_launcher=False):
                line = f"Icon={new}"
        elif sep and key == "Path":
            line = f"Path=/usr/lib/{m.app.name}"
        lines.append(line)
    return "\n".join(lines) + "\n"


def stage(project: Path, src_rel: str, stage_dir: Path, m: Manifest) -> str:
    """Copia um build pronto para o staging FHS. Devolve o layout detectado.

    - arquivo: é o executável, vai para /usr/bin/<exe>
    - pasta com usr/: já é uma raiz FHS, copiada como está
    - outra pasta: pasta do app (estilo bundle do Flutter), vai para /usr/lib/<name>/ com launcher em /usr/bin;
      .desktop na raiz dela vão para /usr/share/applications com os caminhos ajustados
    """
    src = (project / src_rel).resolve()
    if not src.exists():
        raise FileNotFoundError(f"prebuilt não encontrado: {src}")
    exe = m.app.exe
    exclude = m.linux.exclude

    if src.is_file():
        dest = stage_dir / "usr/bin" / exe
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        dest.chmod(0o755)
        return "binário"

    if (src / "usr").is_dir():
        shutil.copytree(src, stage_dir, symlinks=True, dirs_exist_ok=True, ignore=_excluder(src, exclude))
        return "raiz FHS"

    if not (src / exe).is_file():
        raise FileNotFoundError(f"{src} não tem o executável {exe} (ajuste app.binary)")
    desktops = sorted(p for p in src.glob("*.desktop") if p.is_file() and not _excluder(src, exclude)(str(src), [p.name]))
    lib = stage_dir / "usr/lib" / m.app.name
    shutil.copytree(src, lib, symlinks=True, dirs_exist_ok=True,
                    ignore=_excluder(src, exclude, {p.name for p in desktops}))
    (lib / exe).chmod(0o755)
    launcher = stage_dir / "usr/bin" / exe
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text(LAUNCHER.format(name=m.app.name, exe=exe), newline="\n", encoding="utf-8")
    launcher.chmod(0o755)

    apps = stage_dir / "usr/share/applications"
    for d in desktops:
        apps.mkdir(parents=True, exist_ok=True)
        text = d.read_text(encoding="utf-8")
        (apps / d.name).write_text(adapt_desktop(text, src, m), newline="\n", encoding="utf-8")
    return "pasta do app"
