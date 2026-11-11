from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, PackageLoader

STEPS = ["imagem", "instalação", "binário", "ldd", "desktop", "smoke", "tela", "visual", "remoção"]


def write(report_dir: Path, data: dict) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    data = data | {"generated": datetime.now().strftime("%Y-%m-%d %H:%M")}
    (report_dir / "results.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
    for r in data["results"]:
        r["by_step"] = {s["name"]: s for s in r["steps"]}

    env = Environment(loader=PackageLoader("malote.report"), autoescape=True)
    html = env.get_template("report.html.j2").render(**data, step_names=STEPS)
    out = report_dir / "index.html"
    out.write_text(html)
    return out
