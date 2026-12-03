from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import html


def _union(dicts: list[dict]) -> dict:
    out: dict = {}
    for d in dicts:
        for k, v in d.items():
            if isinstance(v, list):
                out.setdefault(k, [])
                out[k] += [x for x in v if x not in out[k]]
            else:
                # chave repetida (ex.: duas referências para a mesma plataforma): vale o primeiro relatório
                out.setdefault(k, v)
    return out


def merge(inputs: list[Path], out: Path) -> Path:
    """Junta os results.json de vários jobs (ex.: Linux, Windows e Mac no Actions) num relatório só."""
    if not inputs:
        raise ValueError("nenhum results.json informado")
    datas = [json.loads(p.read_text(encoding="utf-8")) for p in inputs]

    first = datas[0]["app"]
    for path, d in zip(inputs, datas):
        if (d["app"]["name"], d["app"]["version"]) != (first["name"], first["version"]):
            raise ValueError(f"{path} é de {d['app']['name']} {d['app']['version']}, "
                             f"esperado {first['name']} {first['version']}")

    shots = out / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    results, seen = [], set()
    for path, d in zip(inputs, datas):
        src_shots = path.parent / "shots"
        for r in d["results"]:
            if r["target"] in seen:
                raise ValueError(f"alvo {r['target']} aparece em mais de um relatório")
            seen.add(r["target"])
            names = {r.get("screenshot"), (r.get("visual") or {}).get("diff_image")}
            for s in html.shots_of(r):
                names |= {s["file"], (s.get("visual") or {}).get("diff_image")}
            if r.get("print"):
                names |= {r["print"].get("pdf"), r["print"].get("page")}
            for name in names:
                src = src_shots / name if name else None
                if src and src.exists() and src.resolve() != (shots / name).resolve():
                    shutil.copy2(src, shots / name)
            results.append(r)

    return html.write(out, {
        "app": first,
        "adapter": ", ".join(sorted({d["adapter"] for d in datas})),
        "references": _union([d.get("references", {}) for d in datas]),
        "results": results,
        "packages": sorted({p for d in datas for p in d.get("packages", [])}),
        "skipped": _union([d.get("skipped", {}) for d in datas]),
        "depends": _union([d.get("depends", {}) for d in datas]),
        "unresolved": _union([d.get("unresolved", {}) for d in datas]),
        "runtime": sorted({k for d in datas for k in d.get("runtime", [])}),
    })
