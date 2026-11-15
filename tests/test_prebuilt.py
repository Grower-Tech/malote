import os

import pytest

from malote.manifest import Manifest
from malote.packaging import prebuilt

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
