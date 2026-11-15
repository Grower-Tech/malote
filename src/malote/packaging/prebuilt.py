from __future__ import annotations

import shutil
from pathlib import Path

from ..manifest import Manifest

LAUNCHER = '#!/bin/sh\nexec "/usr/lib/{name}/{exe}" "$@"\n'


def stage(project: Path, src_rel: str, stage_dir: Path, m: Manifest) -> str:
    """Copia um build pronto para o staging FHS. Devolve o layout detectado.

    - arquivo: é o executável, vai para /usr/bin/<exe>
    - pasta com usr/: já é uma raiz FHS, copiada como está
    - outra pasta: pasta do app (estilo bundle do Flutter), vai para /usr/lib/<name>/ com launcher em /usr/bin
    """
    src = (project / src_rel).resolve()
    if not src.exists():
        raise FileNotFoundError(f"prebuilt não encontrado: {src}")
    exe = m.app.exe

    if src.is_file():
        dest = stage_dir / "usr/bin" / exe
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        dest.chmod(0o755)
        return "binário"

    if (src / "usr").is_dir():
        shutil.copytree(src, stage_dir, symlinks=True, dirs_exist_ok=True)
        return "raiz FHS"

    if not (src / exe).is_file():
        raise FileNotFoundError(f"{src} não tem o executável {exe} (ajuste app.binary)")
    lib = stage_dir / "usr/lib" / m.app.name
    shutil.copytree(src, lib, symlinks=True, dirs_exist_ok=True)
    (lib / exe).chmod(0o755)
    launcher = stage_dir / "usr/bin" / exe
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text(LAUNCHER.format(name=m.app.name, exe=exe), newline="\n", encoding="utf-8")
    launcher.chmod(0o755)
    return "pasta do app"
