import json

import pytest
from PIL import Image
from pydantic import ValidationError

from malote import pipeline
from malote.manifest import MANIFEST_NAME, Manifest
from malote.report import html, merge
from malote.runners import Shot, Step, TargetResult
from malote.runners.base import is_network_error, retry_network
from malote.runners.capture import (
    action_shell, capture_command, container_fixture_args, fc_match_command, filter_ldd, font_differences,
    local_fixture_command, parse_fc_match, parse_freeze, parse_print, serial_command, sessions, shot_file,
)


def manifest(**test):
    return Manifest.model_validate({"app": {"name": "a", "version": "1", "gui": True}, "test": test})


def test_defaults_keep_single_capture():
    m = manifest()
    assert m.test.locales == ["C.UTF-8"]
    assert m.test.screen_names == ["inicial"]
    [only] = sessions(m.test.screens)
    assert only.script == "shot inicial\n" and only.seconds == 0 and only.command("app") == "app"


def test_screens_plan():
    m = manifest(screens=[
        {"name": "sobre", "actions": ["click 10 20", "key ctrl+a Return", "type olá mundo", "wait 1.5"]},
        {"name": "fim", "actions": ["dclick 1 2"]},
    ])
    assert m.test.screen_names == ["inicial", "sobre", "fim"]
    [main] = sessions(m.test.screens)
    script, secs = main.script, main.seconds
    assert main.screens == ["inicial", "sobre", "fim"]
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
    assert by_key[("x11", "C.UTF-8", "inicial")]["passed"]
    assert not by_key[("x11", "pt_BR.UTF-8", "sobre")]["passed"]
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


def test_screen_with_args_gets_own_session():
    m = manifest(screens=[
        {"name": "config", "actions": ["key F2"]},
        {"name": "demo", "args": "--demo 'modo rápido'", "actions": ["wait 2"]},
    ])
    main, demo = sessions(m.test.screens)
    assert main.screens == ["inicial", "config"] and main.args is None
    assert demo.screens == ["demo"] and demo.script == "sleep 2\nshot demo\n"
    assert demo.command("/usr/bin/app") == "/usr/bin/app --demo 'modo rápido'"
    assert m.test.screen_names == ["inicial", "config", "demo"]


def test_invalid_args():
    with pytest.raises(ValidationError):
        manifest(screens=[{"name": "x", "args": "--a 'sem fim"}])


def test_fc_match_parse_and_diff():
    cmd = fc_match_command(["sans-serif", "Minha Fonte"])
    assert "fc-match" in cmd and "'Minha Fonte'" in cmd
    out = "sans-serif\tNoto Sans (/usr/share/fonts/noto/NotoSans.ttf)\nserif\t\nmonospace\tDejaVu Sans Mono (/x)\n"
    fonts = parse_fc_match(out)
    assert fonts == {"sans-serif": "Noto Sans (/usr/share/fonts/noto/NotoSans.ttf)", "monospace": "DejaVu Sans Mono (/x)"}
    ref = {"sans-serif": "DejaVu Sans (/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf)",
           "monospace": "DejaVu Sans Mono (/outro/caminho)"}
    # o caminho muda entre distros; só o nome da família conta
    assert font_differences(fonts, ref) == [
        "sans-serif: Noto Sans (/usr/share/fonts/noto/NotoSans.ttf) ≠ DejaVu Sans (/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf)"
    ]


def test_divergence_note_names_font(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text(
        '[app]\nname = "a"\nversion = "1"\n[linux]\ninput = "prebuilt"\nprebuilt = "x"\n'
        '[targets]\nlinux = ["debian-12", "fedora-44"]\n', encoding="utf-8")
    p = pipeline.Project.open(tmp_path, log=lambda _: None)
    results = []
    for target, color, font in [("debian-12", (255, 255, 255), "DejaVu Sans"), ("fedora-44", (0, 0, 0), "Noto Sans")]:
        name = shot_file(target, "C.UTF-8", "inicial")
        _png(tmp_path / name, color)
        r = TargetResult(target, "p", screens=[Shot("C.UTF-8", "inicial", name)])
        r.fonts = {"sans-serif": f"{font} (/f.ttf)"}
        results.append(r)
    pipeline._compare_screens(p, results, tmp_path)
    assert "fontes diferentes da referência: sans-serif: Noto Sans" in results[1].visual["note"]


def test_retry_network():
    calls, sleeps = [], []

    def flaky():
        calls.append(1)
        return (len(calls) == 3), "Could not resolve host: download.opensuse.org"

    assert retry_network(flaky, sleep=sleeps.append)[0] == "ok"
    assert sleeps == [15, 30]

    status, log = retry_network(lambda: (False, "Curl error (6): Couldn't resolve host"), sleep=lambda _: None)
    assert status == "infra" and "infraestrutura" in log

    calls.clear()

    def broken():
        calls.append(1)
        return False, "E: Unable to locate package libfoo"

    assert retry_network(broken, sleep=lambda _: None)[0] == "fail" and len(calls) == 1
    assert is_network_error("Temporary failure resolving 'deb.debian.org'")
    assert not is_network_error("dependency problems prevent configuration")


def test_infra_is_not_ok_but_reported_apart(tmp_path):
    r = TargetResult("opensuse-tw", None, [Step("imagem", "infra", "Could not resolve host")])
    assert not r.ok and r.infra and r.to_dict()["infra"]
    page = html.write(tmp_path, {
        "app": {"name": "demo", "version": "1.0"}, "adapter": "x", "references": {},
        "results": [r.to_dict()], "packages": [], "skipped": {}, "depends": {}, "unresolved": {},
    }).read_text(encoding="utf-8")
    assert 'class="pill infra"' in page and "erro de rede (infra)" in page


def test_report_font_table(tmp_path):
    results = [
        {"target": "debian-12", "package": "p", "ok": True, "platform": "linux", "visual": None, "screenshot": None,
         "fonts": {"sans-serif": "DejaVu Sans (/a.ttf)"}, "steps": []},
        {"target": "fedora-44", "package": "p", "ok": True, "platform": "linux", "visual": None, "screenshot": None,
         "fonts": {"sans-serif": "Noto Sans (/b.ttf)"}, "steps": []},
    ]
    table = html.font_table(results, {"linux": "debian-12"})
    assert table["targets"] == ["debian-12", "fedora-44"]
    assert [c["differs"] for c in table["rows"][0]["cells"]] == [False, True]
    page = html.write(tmp_path, {"app": {"name": "d", "version": "1"}, "adapter": "x",
                                 "references": {"linux": "debian-12"}, "results": results, "packages": [],
                                 "skipped": {}, "depends": {}, "unresolved": {}}).read_text(encoding="utf-8")
    assert "<h2>Fontes</h2>" in page and '<span class="pill fail">Noto Sans</span>' in page


# --- Wayland ---

def test_displays_and_wayland_screens():
    m = manifest(displays=["x11", "wayland"], screens=[
        {"name": "clique", "actions": ["click 1 2"]},
        {"name": "espera", "actions": ["wait 1"]},
        {"name": "demo", "args": "--demo"},
    ])
    assert [s.name for s in m.test.screens_for("x11")] == ["clique", "espera", "demo"]
    # xdotool não existe em Wayland: só telas sem clique/tecla
    assert [s.name for s in m.test.screens_for("wayland")] == ["espera", "demo"]
    assert manifest().test.displays == ["x11"]
    with pytest.raises(ValidationError):
        manifest(displays=["x11", "x11"])
    with pytest.raises(ValidationError):
        manifest(displays=["mir"])


def test_wayland_file_and_command():
    assert shot_file("arch", "C.UTF-8", "inicial", "wayland") == "arch--wayland--C-UTF-8--inicial.png"
    assert shot_file("arch", "C.UTF-8", "inicial") == "arch--C-UTF-8--inicial.png"
    wl = capture_command("wayland", "800x500", 5, "/tmp/o", "pt_BR.UTF-8", "/tmp/p.sh", "app --x")
    assert wl == "sh /tmp/capture-wayland.sh 5 /tmp/o pt_BR.UTF-8 /tmp/p.sh 'app --x'"
    assert capture_command("x11", "800x500", 5, "/tmp/o", "C.UTF-8", "/tmp/p.sh", "app").startswith(
        "sh /tmp/capture.sh 800x500 5 ")


def test_gallery_x11_next_to_wayland():
    shots = lambda t: [  # noqa: E731
        {"locale": "C.UTF-8", "screen": "inicial", "file": f"{t}-w.png", "visual": None, "display": "wayland"},
        {"locale": "C.UTF-8", "screen": "inicial", "file": f"{t}-x.png", "visual": None, "display": "x11"},
    ]
    results = [{"target": t, "platform": "linux", "screens": shots(t)} for t in ["debian-12", "arch"]]
    [group] = html.gallery(results, {"linux": "debian-12"})
    assert [(s["target"], s["display"]) for s in group["shots"]] == [
        ("debian-12", "x11"), ("debian-12", "wayland"), ("arch", "x11"), ("arch", "wayland")]


# --- impressão ---

def test_print_section_and_parse():
    m = manifest(print={"command": "app --imprimir", "timeout": 30})
    assert m.test.print.command == "app --imprimir"
    assert parse_print("x\nMALOTE_PRINT pages=2 bytes=2545\n") == {"pages": 2, "bytes": 2545}
    assert parse_print("MALOTE_PRINT pages=? bytes=10") == {"pages": None, "bytes": 10}
    assert parse_print("malote: nenhum PDF gerado") is None


def test_report_print_and_freeze(tmp_path):
    page = html.write(tmp_path, {
        "app": {"name": "d", "version": "1"}, "adapter": "x", "references": {}, "packages": [],
        "skipped": {}, "depends": {}, "unresolved": {},
        "results": [{"target": "fedora-44", "package": "p", "ok": False, "platform": "linux", "visual": None,
                     "screenshot": None, "steps": [{"name": "impressão", "status": "ok", "log": "", "seconds": 1}],
                     "print": {"pdf": "fedora-44--print.pdf", "page": "fedora-44--print.png", "pages": 1, "bytes": 2048},
                     "freezes": [{"display": "x11", "locale": "C.UTF-8", "screen": "config",
                                  "stack": "Thread 1: Monitor.Wait"}]}],
    }).read_text(encoding="utf-8")
    assert "<h2>Impressão</h2>" in page and "fedora-44--print.png" in page and "2.0 KB" in page
    assert "<h2>Congelamentos</h2>" in page and "tela config" in page and "Monitor.Wait" in page
    assert "<th>impressão</th>" in page


# --- congelamento ---

def test_parse_freeze():
    out = ("malote: sem resposta ao _NET_WM_PING em 5s: App\nMALOTE_FROZEN screen=config\n"
           "MALOTE_STACK_BEGIN\n--- pid 42: app\nThread 1\nMALOTE_STACK_END\nlog do app\n")
    assert parse_freeze(out) == ("config", "--- pid 42: app\nThread 1")
    assert parse_freeze("malote: 1 janela(s) responderam ao _NET_WM_PING") is None
    assert manifest().test.freeze_timeout == 5 and not manifest().test.ibus


# --- fixtures e serial ---

def test_fixture_validation():
    with pytest.raises(ValidationError):
        manifest(fixtures=[{"name": "sim", "command": "x", "mount": "sim"}])  # mount sem image
    with pytest.raises(ValidationError):
        manifest(fixtures=[{"name": "a", "command": "x"}, {"name": "a", "command": "y"}])
    with pytest.raises(ValidationError):
        manifest(serial={"device": "/tmp/../dev/x"})
    assert manifest(serial={}).test.serial.device == "/dev/ttyUSB0"


def test_serial_and_local_fixture_commands():
    m = manifest(serial={"device": "/dev/ttyUSB0", "port": 7100},
                 fixtures=[{"name": "sim", "command": "simulador --porta 50000", "env": {"MODO": "a b"}}])
    cmd = serial_command(m.test.serial)
    assert "tcp-listen:7100" in cmd and "link=/dev/ttyUSB0" in cmd and "mode=666" in cmd
    local = local_fixture_command(m.test.fixtures[0], m.test.serial)
    assert "MODO='a b'" in local and "MALOTE_SERIAL_PORT=7100" in local
    assert "'simulador --porta 50000'" in local and local.endswith("echo $!")


def test_container_fixture_args(tmp_path):
    (tmp_path / "sim").mkdir()
    m = manifest(serial={}, fixtures=[{"name": "sim", "image": "docker.io/library/python:3.13-slim",
                                       "command": "python sim.py", "mount": "sim"}])
    args = container_fixture_args(m.test.fixtures[0], m.test.serial, "malote-test-x", tmp_path, "malote=1")
    assert args[:2] == ["run", "-d"]
    assert "--network" in args and args[args.index("--network") + 1] == "container:malote-test-x"
    assert f"{(tmp_path / 'sim').resolve()}:/fixture:ro" in args
    assert "MALOTE_SERIAL_PORT=7000" in args
    assert args[-5:] == ["--entrypoint", "sh", "docker.io/library/python:3.13-slim", "-c", "python sim.py"]
    with pytest.raises(FileNotFoundError):
        container_fixture_args(m.test.fixtures[0].model_copy(update={"mount": "nada"}), None, "c", tmp_path, "l")
