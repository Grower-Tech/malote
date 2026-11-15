from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, PackageLoader

STEPS = ["imagem", "pacote", "instalação", "binário", "ldd", "desktop", "smoke", "tela", "visual", "remoção"]


def write(report_dir: Path, data: dict) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    data = data | {"generated": datetime.now().strftime("%Y-%m-%d %H:%M")}
    (report_dir / "results.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    for r in data["results"]:
        r["by_step"] = {s["name"]: s for s in r["steps"]}
    data["platforms"] = sorted({r.get("platform", "linux") for r in data["results"]})
    data.setdefault("references", {})

    env = Environment(loader=PackageLoader("malote.report"), autoescape=True)
    present = {s for r in data["results"] for s in r["by_step"]}
    step_names = [s for s in STEPS if s in present or s == "visual"]
    html = env.get_template("report.html.j2").render(**data, step_names=step_names)
    out = report_dir / "index.html"
    out.write_text(html, encoding="utf-8", newline="\n")
    return out
