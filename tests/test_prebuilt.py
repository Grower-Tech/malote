import os

import pytest

from malote.manifest import Manifest
from malote.packaging import desktop, prebuilt

posix_only = pytest.mark.skipif(os.name != "posix", reason="bits de permissão só existem em POSIX")


def manifest(**app):
    return Manifest.model_validate({"app": {"name": "demo", "version": "1", **app}})


def test_single_binary(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out/demo-bin").write_bytes(b"\x7fELF")
    stage = tmp_path / "stage"
    assert prebuilt.stage(tmp_path, "out/demo-bin", stage, manifest()) == "binário"
    assert (stage / "usr/bin/demo").read_bytes() == b"\x7fELF"


def test_fhs_root(tmp_path):
    (tmp_path / "root/usr/share/demo").mkdir(parents=True)
    (tmp_path / "root/usr/share/demo/data.txt").write_text("x", encoding="utf-8")
    stage = tmp_path / "stage"
    assert prebuilt.stage(tmp_path, "root", stage, manifest()) == "raiz FHS"
    assert (stage / "usr/share/demo/data.txt").exists()


def test_app_dir_with_launcher(tmp_path):
    bundle = tmp_path / "bundle"
    (bundle / "lib").mkdir(parents=True)
    (bundle / "Demo").write_bytes(b"\x7fELF")
    (bundle / "lib/libapp.so").write_bytes(b"")
    stage = tmp_path / "stage"
    assert prebuilt.stage(tmp_path, "bundle", stage, manifest(binary="Demo")) == "pasta do app"
    assert (stage / "usr/lib/demo/lib/libapp.so").exists()
    launcher = (stage / "usr/bin/Demo").read_bytes()
    assert launcher == b'#!/bin/sh\nexec "/usr/lib/demo/Demo" "$@"\n'


@posix_only
def test_app_dir_modes(tmp_path):
    (tmp_path / "bundle").mkdir()
    (tmp_path / "bundle/demo").write_bytes(b"\x7fELF")
    stage = tmp_path / "stage"
    prebuilt.stage(tmp_path, "bundle", stage, manifest())
    assert (stage / "usr/bin/demo").stat().st_mode & 0o777 == 0o755
    assert (stage / "usr/lib/demo/demo").stat().st_mode & 0o111


def test_missing_exe_in_app_dir(tmp_path):
    (tmp_path / "bundle").mkdir()
    with pytest.raises(FileNotFoundError, match="executável"):
        prebuilt.stage(tmp_path, "bundle", tmp_path / "stage", manifest())


def test_missing_path(tmp_path):
    with pytest.raises(FileNotFoundError):
        prebuilt.stage(tmp_path, "nada", tmp_path / "stage", manifest())


def test_app_dir_uses_project_desktop_and_excludes(tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "Supervisorio").write_bytes(b"\x7fELF")
    (bundle / "Monitor").write_bytes(b"\x7fELF")
    (bundle / "icone.png").write_bytes(b"png")
    (bundle / "instalar.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (bundle / "supervisorio.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Supervisório\n"
        'Exec="/opt/Supervisorio v2/Supervisorio" --full %U\nTryExec=/opt/Supervisorio v2/Supervisorio\n'
        "Icon=/opt/Supervisorio v2/icone.png\nPath=/opt/Supervisorio v2\n", encoding="utf-8")
    (bundle / "monitor.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Monitor\nExec=./Monitor\nIcon=utilities-system-monitor\n",
        encoding="utf-8")
    m = Manifest.model_validate({"app": {"name": "supervisorio", "version": "1", "binary": "Supervisorio", "gui": True},
                                 "linux": {"input": "prebuilt", "prebuilt": "bundle", "exclude": ["instalar.sh"]}})
    stage = tmp_path / "stage"
    prebuilt.stage(tmp_path, "bundle", stage, m)

    lib = stage / "usr/lib/supervisorio"
    assert not (lib / "instalar.sh").exists() and not (lib / "supervisorio.desktop").exists()
    apps = stage / "usr/share/applications"
    sup = (apps / "supervisorio.desktop").read_text(encoding="utf-8")
    assert "Exec=Supervisorio --full %U" in sup
    assert "TryExec=Supervisorio" in sup
    assert "Icon=/usr/lib/supervisorio/icone.png" in sup and "Path=/usr/lib/supervisorio" in sup
    mon = (apps / "monitor.desktop").read_text(encoding="utf-8")
    assert "Exec=/usr/lib/supervisorio/Monitor" in mon and "Icon=utilities-system-monitor" in mon

    # o .desktop do projeto vale: o malote não gera outro, e a captura abre o app principal
    desktop.finalize(tmp_path, stage, m)
    assert sorted(p.name for p in apps.iterdir()) == ["monitor.desktop", "supervisorio.desktop"]
    assert desktop.launch_command(stage, m) == "Supervisorio --full"
