import json

import pytest
from PIL import Image
from pydantic import ValidationError

from malote import pipeline
from malote.manifest import MANIFEST_NAME, Manifest
from malote.report import html, merge
from malote.runners import Shot, TargetResult
from malote.runners.capture import action_shell, filter_ldd, plan, shot_file


def manifest(**test):
    return Manifest.model_validate({"app": {"name": "a", "version": "1", "gui": True}, "test": test})


def test_defaults_keep_single_capture():
    m = manifest()
    assert m.test.locales == ["C.UTF-8"]
    assert m.test.screen_names == ["inicial"]
    script, secs = plan(m.test.screens)
    assert script == "shot inicial\n" and secs == 0


def test_screens_plan():
    m = manifest(screens=[
        {"name": "sobre", "actions": ["click 10 20", "key ctrl+a Return", "type olá mundo", "wait 1.5"]},
        {"name": "fim", "actions": ["dclick 1 2"]},
    ])
    assert m.test.screen_names == ["inicial", "sobre", "fim"]
    script, secs = plan(m.test.screens)
    lines = script.splitlines()
    assert lines[0] == "shot inicial"
    assert lines[1].startswith("xdotool mousemove --sync 10 20 click 1")
    assert lines[2].startswith("xdotool key --clearmodifiers ctrl+a Return")
    assert lines[3].startswith("xdotool type --delay 20 -- 'olá mundo'")
    assert lines[4] == "sleep 1.5"
    assert lines[5] == "shot sobre"
    assert "click --repeat 2 1" in lines[6] and lines[7] == "shot fim"
    assert secs > 1.5


def test_type_is_shell_quoted():
    cmd, _ = action_shell("type $(rm -rf /); `x`")
    assert "'$(rm -rf /); `x`'" in cmd


@pytest.mark.parametrize("bad", [
    {"screens": [{"name": "x", "actions": ["click a b"]}]},
    {"screens": [{"name": "x", "actions": ["key ctrl+a; rm"]}]},
    {"screens": [{"name": "inicial"}]},
    {"screens": [{"name": "x"}, {"name": "x"}]},
    {"locales": []},
    {"locales": ["pt_BR.UTF-8; rm -rf /"]},
    {"locales": ["C.UTF-8", "C.UTF-8"]},
])
def test_invalid_test_section(bad):
    with pytest.raises(ValidationError):
        manifest(**bad)


def test_locales_accepted():
    assert manifest(locales=["C.UTF-8", "pt_BR.UTF-8", "de_DE.UTF-8@euro", "tr_TR"]).test.locales[1] == "pt_BR.UTF-8"


def test_shot_file():
    assert shot_file("debian-12", "pt_BR.UTF-8", "sobre") == "debian-12--pt-BR-UTF-8--sobre.png"


def test_ldd_ignore():
    out = (
        "/usr/lib/a/x.so: \tlibfoo.so.1 => not found\n"
        "/usr/lib/a/y.so: \tlibbar.so.2 => not found\n"
    )
    missing, ignored = filter_ldd(out, ["libfoo.so.1"])
    assert missing == ["/usr/lib/a/y.so: \tlibbar.so.2 => not found"]
    assert ignored == ["/usr/lib/a/x.so: \tlibfoo.so.1 => not found"]
    assert filter_ldd(out, ["libfoo.so.1", "libbar.so.2"])[0] == []
    assert filter_ldd("", [])[0] == []


def _png(path, color):
    Image.new("RGB", (64, 48), color).save(path)


def test_compare_per_locale_and_screen(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text(
        '[app]\nname = "a"\nversion = "1"\n[linux]\ninput = "prebuilt"\nprebuilt = "x"\n'
        '[targets]\nlinux = ["debian-12", "fedora-44"]\n', encoding="utf-8")
    p = pipeline.Project.open(tmp_path, log=lambda _: None)
    shots = tmp_path / "shots"
    shots.mkdir()
    results = []
    for target in ["debian-12", "fedora-44"]:
        r = TargetResult(target, "p")
        for loc in ["C.UTF-8", "pt_BR.UTF-8"]:
            for screen in ["inicial", "sobre"]:
                name = shot_file(target, loc, screen)
                # só a tela "sobre" em pt_BR diverge no fedora
                broken = target == "fedora-44" and loc == "pt_BR.UTF-8" and screen == "sobre"
                _png(shots / name, (255, 0, 0) if broken else (255, 255, 255))
                r.screens.append(Shot(loc, screen, name))
        results.append(r)

    pipeline._compare_screens(p, results, shots)
    fed = results[1]
    by_key = {s.key: s.visual for s in fed.screens}
    assert by_key[("C.UTF-8", "inicial")]["passed"]
    assert not by_key[("pt_BR.UTF-8", "sobre")]["passed"]
    assert fed.visual["screen"] == "sobre" and fed.visual["locale"] == "pt_BR.UTF-8"
    assert (shots / "fedora-44--pt-BR-UTF-8--sobre.diff.png").exists()
    assert results[0].visual is None  # referência


def test_report_gallery_and_merge(tmp_path):
    src = tmp_path / "linux"
    (src / "shots").mkdir(parents=True)
    screens = []
    for loc, screen in [("C.UTF-8", "inicial"), ("pt_BR.UTF-8", "inicial")]:
        name = shot_file("debian-12", loc, screen)
        (src / "shots" / name).write_bytes(b"png")
        screens.append({"locale": loc, "screen": screen, "file": name, "visual": None})
    page = html.write(src, {
        "app": {"name": "demo", "version": "1.0"}, "adapter": "dotnet",
        "references": {"linux": "debian-12"},
        "results": [{"target": "debian-12", "package": "p", "ok": True, "platform": "linux", "visual": None,
                     "screenshot": screens[0]["file"], "screens": screens,
                     "steps": [{"name": "tela", "status": "ok", "log": "", "seconds": 1}]}],
        "packages": [], "skipped": {}, "depends": {}, "unresolved": {},
        "runtime": ["icu (libicuuc.so.*)"],
    }).read_text(encoding="utf-8")
    assert "inicial · pt_BR.UTF-8" in page and "debian-12--pt-BR-UTF-8--inicial.png" in page
    assert "icu (libicuuc.so.*)" in page

    merge.merge([src / "results.json"], tmp_path / "out")
    assert (tmp_path / "out/shots/debian-12--pt-BR-UTF-8--inicial.png").exists()
    data = json.loads((tmp_path / "out/results.json").read_text(encoding="utf-8"))
    assert data["runtime"] == ["icu (libicuuc.so.*)"]
