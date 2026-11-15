import os

import pytest

from malote.manifest import Manifest
from malote.packaging import desktop, nfpm


def manifest(**app):
    return Manifest.model_validate({"app": {"name": "demo", "version": "1.2", "gui": True, **app}})


posix_only = pytest.mark.skipif(os.name != "posix", reason="symlinks e bits de permissão")


def make_stage(tmp_path):
    stage = tmp_path / "stage"
    (stage / "usr/bin").mkdir(parents=True)
    exe = stage / "usr/bin/demo"
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    exe.chmod(0o755)
    (stage / "usr/lib/demo").mkdir(parents=True)
    (stage / "usr/lib/demo/libx.so.1.0").write_text("", encoding="utf-8")
    os.symlink("libx.so.1.0", stage / "usr/lib/demo/libx.so.1")
    return stage


@posix_only
def test_contents(tmp_path):
    entries = {e["dst"]: e for e in nfpm.contents(make_stage(tmp_path))}
    assert entries["/usr/bin/demo"]["file_info"]["mode"] == 0o755
    assert entries["/usr/bin/demo"]["src"] == "/stage/usr/bin/demo"
    assert entries["/usr/lib/demo/libx.so.1"] == {"src": "libx.so.1.0", "dst": "/usr/lib/demo/libx.so.1", "type": "symlink"}
    assert "/usr/bin" not in entries


@posix_only
def test_config_overrides(tmp_path):
    cfg = nfpm.config(manifest(), make_stage(tmp_path), {"deb": ["libc6"], "rpm": ["libc.so.6()(64bit)"]})
    assert cfg["overrides"]["deb"]["depends"] == ["libc6"]
    assert cfg["name"] == "demo" and cfg["version"] == "1.2"


@posix_only
def test_desktop_generated(tmp_path):
    stage = make_stage(tmp_path)
    desktop.finalize(tmp_path, stage, manifest(summary="oi"))
    text = (stage / "usr/share/applications/demo.desktop").read_text(encoding="utf-8")
    assert "Exec=demo" in text and "Comment=oi" in text and "Icon=" not in text
    assert desktop.launch_command(stage, manifest()) == "demo"


@posix_only
def test_desktop_existing_kept_and_field_codes(tmp_path):
    stage = make_stage(tmp_path)
    apps = stage / "usr/share/applications"
    apps.mkdir(parents=True)
    (apps / "custom.desktop").write_text("[Desktop Entry]\nExec=demo --flag %U\n", encoding="utf-8")
    desktop.finalize(tmp_path, stage, manifest())
    assert [p.name for p in apps.iterdir()] == ["custom.desktop"]
    assert desktop.launch_command(stage, manifest()) == "demo --flag"


@posix_only
def test_icon_installed(tmp_path):
    stage = make_stage(tmp_path)
    (tmp_path / "icon.svg").write_text("<svg/>", encoding="utf-8")
    desktop.finalize(tmp_path, stage, manifest(icon="icon.svg"))
    assert (stage / "usr/share/icons/hicolor/scalable/apps/demo.svg").exists()
    assert "Icon=demo" in (stage / "usr/share/applications/demo.desktop").read_text(encoding="utf-8")


def test_file_mode_without_posix(tmp_path):
    elf_file, script, data = tmp_path / "bin", tmp_path / "run", tmp_path / "x.txt"
    elf_file.write_bytes(b"\x7fELF....")
    script.write_bytes(b"#!/bin/sh\n")
    data.write_bytes(b"oi")
    assert [nfpm.file_mode(f, posix=False) for f in (elf_file, script, data)] == [0o755, 0o755, 0o644]
