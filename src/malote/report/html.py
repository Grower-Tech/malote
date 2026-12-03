from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, PackageLoader

STEPS = ["imagem", "pacote", "instalação", "binário", "ldd", "desktop", "fixtures", "smoke", "impressão", "tela",
         "visual", "remoção"]


def shots_of(r: dict) -> list[dict]:
    """Capturas de um alvo; results.json antigos só têm `screenshot`."""
    if r.get("screens"):
        return r["screens"]
    if r.get("screenshot"):
        return [{"locale": "", "screen": "", "file": r["screenshot"], "visual": r.get("visual")}]
    return []


def gallery(results: list[dict], references: dict[str, str]) -> list[dict]:
    """Agrupa as capturas por (tela, locale): distros lado a lado e, em cada distro, X11 ao lado de Wayland."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in results:
        is_ref = r["target"] == references.get(r.get("platform", "linux"))
        for s in sorted(shots_of(r), key=lambda s: s.get("display", "x11") != "x11"):
            groups.setdefault((s["screen"], s["locale"]), []).append(
                {"display": "x11"} | s | {"target": r["target"], "is_ref": is_ref})
    out = []
    for (sc, loc), shots in groups.items():
        order = {r["target"]: i for i, r in enumerate(results)}
        shots.sort(key=lambda s: (order[s["target"]], s["display"] != "x11"))
        out.append({"screen": sc, "locale": loc, "shots": shots})
    return out


def _font_name(match: str) -> str:
    return match.split(" (", 1)[0]


def font_table(results: list[dict], references: dict[str, str]) -> dict | None:
    """Família -> fonte escolhida em cada alvo, marcando o que difere da referência da plataforma."""
    cols = [r for r in results if r.get("fonts")]
    if not cols:
        return None
    by_target = {r["target"]: r for r in cols}
    rows = []
    for fam in dict.fromkeys(f for r in cols for f in r["fonts"]):
        cells = []
        for r in cols:
            value = r["fonts"].get(fam)
            ref = by_target.get(references.get(r.get("platform", "linux"), ""))
            ref_value = ref["fonts"].get(fam) if ref and ref is not r else None
            name, _, file = (value or "–").partition(" (")
            cells.append({"name": name, "file": file.rstrip(")"),
                          "differs": bool(value and ref_value and _font_name(value) != _font_name(ref_value))})
        rows.append({"family": fam, "cells": cells})
    return {"targets": [r["target"] for r in cols], "rows": rows}


def write(report_dir: Path, data: dict) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    data = data | {"generated": datetime.now().strftime("%Y-%m-%d %H:%M")}
    (report_dir / "results.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    for r in data["results"]:
        r["by_step"] = {s["name"]: s for s in r["steps"]}
    data["platforms"] = sorted({r.get("platform", "linux") for r in data["results"]})
    data.setdefault("references", {})
    data.setdefault("runtime", [])
    data["gallery"] = gallery(data["results"], data["references"])
    data["fonts"] = font_table(data["results"], data["references"])
    data["multi_display"] = len({s["display"] for g in data["gallery"] for s in g["shots"]}) > 1
    data["prints"] = [r | {"print": r["print"]} for r in data["results"] if r.get("print")]
    data["freezes"] = [f | {"target": r["target"]} for r in data["results"] for f in r.get("freezes") or []]
    data["infra_count"] = sum(1 for r in data["results"] if any(s["status"] == "infra" for s in r["steps"]))

    env = Environment(loader=PackageLoader("malote.report"), autoescape=True)
    present = {s for r in data["results"] for s in r["by_step"]}
    step_names = [s for s in STEPS if s in present or s == "visual"]
    html = env.get_template("report.html.j2").render(**data, step_names=step_names)
    out = report_dir / "index.html"
    out.write_text(html, encoding="utf-8", newline="\n")
    return out
