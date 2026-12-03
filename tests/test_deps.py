import json
import shutil
import sys

import pytest
from pathlib import Path

from malote.deps import elf, resolver, runtime
from malote.manifest import Manifest
from malote.targets.registry import get


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="precisa de um ELF real")
def test_scan_real_binary(tmp_path):
    stage = tmp_path / "stage"
    (stage / "usr/bin").mkdir(parents=True)
    shutil.copy(Path(sys.executable).resolve(), stage / "usr/bin/py")
    scan = elf.scan(stage)
    assert "libc.so.6" in scan.needed
    assert "libc.so.6" in scan.external


def test_bundled_libs_not_external(tmp_path):
    stage = tmp_path / "stage"
    (stage / "usr/lib/app").mkdir(parents=True)
    (stage / "usr/lib/app/libbundled.so.1").write_text("", encoding="utf-8")
    scan = elf.ElfScan(needed={"libbundled.so.1", "libc.so.6"}, provided={"libbundled.so.1"})
    assert scan.external == {"libc.so.6"}
    assert "libbundled.so.1" in elf.scan(stage).provided


def test_pick_package():
    assert resolver.pick_package("deb", "libgtk-3-0t64\nlibgtk-3-dev\n") == "libgtk-3-0t64"
    assert resolver.pick_package("archlinux", "extra/gtk3\n") == "gtk3"
    assert resolver.pick_package("deb", "") is None


def test_rpm_apk_use_soname_directly():
    m = Manifest.model_validate({"app": {"name": "a", "version": "1"}, "formats": {"enabled": ["rpm", "apk"]}})
    res = resolver.resolve(m, {"libX11.so.6"}, [get("fedora-44"), get("alpine-3")], images={})
    assert res.depends["rpm"] == ["libX11.so.6()(64bit)"]
    assert res.depends["apk"] == ["so:libX11.so.6"]


def test_deb_alternatives_across_distros(monkeypatch):
    answers = {"debian-12": {"libgtk-3.so.0": "libgtk-3-0"}, "ubuntu-24.04": {"libgtk-3.so.0": "libgtk-3-0t64"}}
    monkeypatch.setattr(resolver, "query_target", lambda t, image, queries: answers[t.name])
    m = Manifest.model_validate({
        "app": {"name": "a", "version": "1"},
        "deps": {"overrides": {"deb": {"extra": ["libgl1"]}}},
    })
    res = resolver.resolve(m, {"libgtk-3.so.0"}, [get("debian-12"), get("ubuntu-24.04")], images={"debian-12": "x", "ubuntu-24.04": "x"})
    assert res.depends["deb"] == ["libgtk-3-0 | libgtk-3-0t64", "libgl1"]


def test_unresolved_reported(monkeypatch):
    monkeypatch.setattr(resolver, "query_target", lambda t, image, queries: {k: None for k in queries})
    m = Manifest.model_validate({"app": {"name": "a", "version": "1"}})
    res = resolver.resolve(m, {"libnope.so.9"}, [get("arch")], images={"arch": "x"})
    assert res.unresolved == {"arch": ["libnope.so.9"]}
    assert res.depends["archlinux"] == []


def dotnet_stage(tmp_path, config: dict | None = None, extra: list[str] = ()):
    stage = tmp_path / "stage"
    app = stage / "usr/lib/app"
    app.mkdir(parents=True)
    for name in ["libcoreclr.so", "libSystem.Native.so", *extra]:
        (app / name).write_bytes(b"")
    if config is not None:
        (app / "app.runtimeconfig.json").write_text(
            json.dumps({"runtimeOptions": {"configProperties": config}}), encoding="utf-8")
    return stage


def test_runtime_dotnet_needs_icu_and_openssl(tmp_path):
    assert runtime.detect(dotnet_stage(tmp_path, {})) == [runtime.ICU, runtime.OPENSSL]


def test_runtime_dotnet_invariant_skips_icu(tmp_path):
    stage = dotnet_stage(tmp_path, {"System.Globalization.Invariant": True})
    assert runtime.detect(stage) == [runtime.OPENSSL]


def test_runtime_dotnet_bundled_icu_skips_icu(tmp_path):
    assert runtime.detect(dotnet_stage(tmp_path, extra=["libicuuc.so.74"])) == [runtime.OPENSSL]


def test_runtime_nothing_without_dotnet(tmp_path):
    (tmp_path / "usr/bin").mkdir(parents=True)
    (tmp_path / "usr/bin/a").write_bytes(b"\x7fELF")
    assert runtime.detect(tmp_path) == []


def test_runtime_libs_resolved_per_target(monkeypatch):
    seen = {}

    def fake(t, image, queries):
        seen[t.name] = queries
        pkgs = {
            "debian-12": "libicu72", "ubuntu-24.04": "libicu74",
            "fedora-44": "libicu", "opensuse-tw": "libicu77", "arch": "icu",
        }
        ssl = {"debian-12": "libssl3", "ubuntu-24.04": "libssl3t64", "arch": "openssl"}
        return {k: (pkgs[t.name] if k.startswith("icu") else ssl.get(t.name)) for k in queries}

    monkeypatch.setattr(resolver, "query_target", fake)
    m = Manifest.model_validate({"app": {"name": "a", "version": "1"}})
    targets = [get(n) for n in ["debian-12", "ubuntu-24.04", "fedora-44", "opensuse-tw", "arch"]]
    res = resolver.resolve(m, set(), targets, images={t.name: "x" for t in targets},
                           runtime=[runtime.ICU, runtime.OPENSSL])
    assert res.depends["deb"] == ["libicu72 | libicu74", "libssl3 | libssl3t64"]
    # rpm: OpenSSL tem soname fixo e vai direto; ICU muda de nome e vira dependência rica
    assert res.depends["rpm"] == ["libssl.so.3()(64bit)", "(libicu or libicu77)"]
    assert res.depends["archlinux"] == ["icu", "openssl"]
    assert res.unresolved == {}
    assert "libicuuc" in seen["debian-12"][runtime.ICU.key] and "apt-file" in seen["debian-12"][runtime.ICU.key]
    assert "%{name}" in seen["fedora-44"][runtime.ICU.key]
    assert list(seen["fedora-44"]) == [runtime.ICU.key]


def test_runtime_lib_ignored(monkeypatch):
    monkeypatch.setattr(resolver, "query_target", lambda t, image, queries: {k: "x" for k in queries})
    m = Manifest.model_validate({"app": {"name": "a", "version": "1"},
                                 "deps": {"overrides": {"rpm": {"ignore": ["icu", "openssl"]}}}})
    res = resolver.resolve(m, set(), [get("fedora-44")], images={"fedora-44": "x"},
                           runtime=[runtime.ICU, runtime.OPENSSL])
    assert res.depends["rpm"] == []


def test_alternatives():
    assert resolver.alternatives("deb", ["a", "b"]) == "a | b"
    assert resolver.alternatives("rpm", ["a"]) == "a"
    assert resolver.alternatives("rpm", ["a", "b"]) == "(a or b)"


def test_pattern_commands_format():
    for t in ["debian-12", "fedora-44", "opensuse-tw", "arch"]:
        cmd = get(t).family.resolve_pattern.format(regex=runtime.ICU.regex, glob=runtime.ICU.glob)
        assert "libicuuc" in cmd and "{" not in cmd.replace("%{name}", "").replace("{ gsub", "")


def test_runtime_avalonia_x11(tmp_path):
    stage = dotnet_stage(tmp_path, {"System.Globalization.Invariant": True}, extra=["Avalonia.X11.dll"])
    assert [lib.name for lib in runtime.detect(stage)] == ["openssl", "x11", "ice", "sm", "fontconfig"]


def test_avalonia_libs_rpm_direct_and_no_duplicates(monkeypatch):
    monkeypatch.setattr(resolver, "query_target", lambda t, image, queries: {k: "x" for k in queries})
    m = Manifest.model_validate({"app": {"name": "a", "version": "1"}})
    res = resolver.resolve(m, {"libfontconfig.so.1"}, [get("fedora-44")], images={"fedora-44": "x"},
                           runtime=runtime.AVALONIA_X11)
    assert res.depends["rpm"] == [
        "libfontconfig.so.1()(64bit)", "libX11.so.6()(64bit)", "libICE.so.6()(64bit)", "libSM.so.6()(64bit)",
    ]


def test_optional_applies_to_every_format(monkeypatch):
    monkeypatch.setattr(resolver, "query_target", lambda t, image, queries: {k: "pkg-" + k for k in queries})
    m = Manifest.model_validate({"app": {"name": "a", "version": "1"},
                                 "deps": {"optional": ["liblttng-ust.so.0", "icu"]}})
    targets = [get("debian-12"), get("fedora-44"), get("arch")]
    res = resolver.resolve(m, {"liblttng-ust.so.0", "libc.so.6"}, targets, images={t.name: "x" for t in targets},
                           runtime=[runtime.ICU])
    assert res.depends == {"archlinux": ["pkg-libc.so.6"], "deb": ["pkg-libc.so.6"], "rpm": ["libc.so.6()(64bit)"]}
    assert m.deps.ignored("deb") == {"liblttng-ust.so.0", "icu"}
