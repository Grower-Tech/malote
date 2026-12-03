from __future__ import annotations

import re
import shutil
from pathlib import Path

from ..manifest import Manifest

FIELD_CODE = re.compile(r"\s*%[fFuUdDnNickvm]")


def apps_dir(stage: Path) -> Path:
    return stage / "usr/share/applications"


def finalize(project: Path, stage: Path, m: Manifest) -> None:
    """Adiciona .desktop e ícone quando o build do projeto não instalou os próprios."""
    if m.app.icon:
        icon = project / m.app.icon
        sub = "scalable/apps" if icon.suffix == ".svg" else "256x256/apps"
        dest = stage / "usr/share/icons/hicolor" / sub / f"{m.app.name}{icon.suffix}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(icon, dest)

    if not m.app.gui or any(apps_dir(stage).glob("*.desktop")):
        return
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        f"Name={m.app.name}",
        f"Comment={m.app.summary}" if m.app.summary else None,
        f"Exec={m.app.exe}",
        f"Icon={m.app.name}" if m.app.icon else None,
        "Terminal=false",
        "Categories=" + "".join(f"{c};" for c in m.app.categories),
    ]
    apps_dir(stage).mkdir(parents=True, exist_ok=True)
    (apps_dir(stage) / f"{m.app.name}.desktop").write_text("\n".join(l for l in lines if l) + "\n", encoding="utf-8", newline="\n")


def launch_command(stage: Path, m: Manifest) -> str:
    """Exec do .desktop do app; com vários (ex.: app + monitor), prefere o que roda app.exe."""
    found = []
    for f in sorted(apps_dir(stage).glob("*.desktop")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("Exec="):
                found.append(FIELD_CODE.sub("", line[5:]).strip())
                break
    for cmd in found:
        program = cmd.split()[0].strip('"') if cmd.split() else ""
        if Path(program).name == m.app.exe:
            return cmd
    return found[0] if found else m.app.exe
