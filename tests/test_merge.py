import json

import pytest

from malote.report import html, merge


def report(dir, platform, target, screenshot=True, **app):
    shots = dir / "shots"
    shots.mkdir(parents=True)
    if screenshot:
        (shots / f"{target}.png").write_bytes(b"png")
    html.write(dir, {
        "app": {"name": "demo", "version": "1.0", **app},
        "adapter": "rust",
        "references": {platform: target},
        "results": [{"target": target, "package": "p", "ok": True, "platform": platform, "visual": None,
                     "screenshot": f"{target}.png" if screenshot else None,
                     "steps": [{"name": "instalação", "status": "ok", "log": "", "seconds": 1}]}],
        "packages": [f"{target}.pkg"],
        "skipped": {},
        "depends": {"deb": ["libc6"]} if platform == "linux" else {},
        "unresolved": {},
    })
    return dir / "results.json"


def test_merge_platforms(tmp_path):
    a = report(tmp_path / "linux", "linux", "debian-12")
    b = report(tmp_path / "win", "windows", "windows")
    out = merge.merge([a, b], tmp_path / "final")
    data = json.loads((tmp_path / "final/results.json").read_text(encoding="utf-8"))
    assert [r["target"] for r in data["results"]] == ["debian-12", "windows"]
    assert data["references"] == {"linux": "debian-12", "windows": "windows"}
    assert data["packages"] == ["debian-12.pkg", "windows.pkg"]
    assert (tmp_path / "final/shots/windows.png").exists()
    page = out.read_text(encoding="utf-8")
    assert "<th>plataforma</th>" in page and "(referência)" in page


def test_merge_rejects_other_app(tmp_path):
    a = report(tmp_path / "a", "linux", "debian-12")
    b = report(tmp_path / "b", "windows", "windows", version="2.0")
    with pytest.raises(ValueError, match="esperado"):
        merge.merge([a, b], tmp_path / "out")


def test_merge_rejects_duplicate_target(tmp_path):
    a = report(tmp_path / "a", "linux", "debian-12")
    b = report(tmp_path / "b", "linux", "debian-12")
    with pytest.raises(ValueError, match="mais de um"):
        merge.merge([a, b], tmp_path / "out")


def test_merge_keeps_first_reference(tmp_path):
    a = report(tmp_path / "a", "linux", "debian-12")
    b = report(tmp_path / "b", "linux", "arch")
    merge.merge([a, b], tmp_path / "out")
    data = json.loads((tmp_path / "out/results.json").read_text(encoding="utf-8"))
    assert data["references"] == {"linux": "debian-12"}
