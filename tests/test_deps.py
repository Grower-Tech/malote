import shutil
import sys

import pytest
from pathlib import Path

from malote.deps import elf, resolver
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
    monkeypatch.setattr(resolver, "query_target", lambda t, image, sos: answers[t.name])
    m = Manifest.model_validate({
        "app": {"name": "a", "version": "1"},
        "deps": {"overrides": {"deb": {"extra": ["libgl1"]}}},
    })
    res = resolver.resolve(m, {"libgtk-3.so.0"}, [get("debian-12"), get("ubuntu-24.04")], images={"debian-12": "x", "ubuntu-24.04": "x"})
    assert res.depends["deb"] == ["libgtk-3-0 | libgtk-3-0t64", "libgl1"]


def test_unresolved_reported(monkeypatch):
    monkeypatch.setattr(resolver, "query_target", lambda t, image, sos: {s: None for s in sos})
    m = Manifest.model_validate({"app": {"name": "a", "version": "1"}})
    res = resolver.resolve(m, {"libnope.so.9"}, [get("arch")], images={"arch": "x"})
    assert res.unresolved == {"arch": ["libnope.so.9"]}
    assert res.depends["archlinux"] == []
