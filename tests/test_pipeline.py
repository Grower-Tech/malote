import pytest

from malote import pipeline
from malote.manifest import MANIFEST_NAME


def project(tmp_path, toml):
    (tmp_path / MANIFEST_NAME).write_text(toml, encoding="utf-8")
    (tmp_path / "Cargo.toml").touch()
    return pipeline.Project.open(tmp_path, log=lambda _: None)


def test_target_selection(tmp_path):
    p = project(tmp_path, """
[app]
name = "a"
version = "1"
platforms = ["linux", "windows"]
[formats]
enabled = ["deb"]
[targets]
linux = ["debian-12", "fedora-44", "alpine-3"]
""")
    chosen, skipped = p.targets()
    assert [t.name for t in chosen] == ["debian-12"]
    assert "formats.enabled" in skipped["fedora-44"]
    assert "windows" in skipped["windows"] and "não implementado" in skipped["windows"]
    assert "alpine-3" in skipped


def test_platform_not_enabled(tmp_path):
    p = project(tmp_path, '[app]\nname = "a"\nversion = "1"\n')
    _, skipped = p.targets(["windows"])
    assert "app.platforms" in skipped["windows"]


def test_unknown_target(tmp_path):
    p = project(tmp_path, '[app]\nname = "a"\nversion = "1"\n')
    with pytest.raises(ValueError, match="desconhecido"):
        p.targets(["haiku"])


def test_prebuilt_skips_adapter_detection(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text('[app]\nname = "a"\nversion = "1"\n[linux]\ninput = "prebuilt"\nprebuilt = "x"\n', encoding="utf-8")
    p = pipeline.Project.open(tmp_path, log=lambda _: None)
    assert p.adapter is None and p.adapter_name == "prebuilt"


def test_prebuilt_build_without_podman(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    (tmp_path / "out").mkdir()
    (tmp_path / "out/a").write_bytes(b"\x7fELF")
    (tmp_path / MANIFEST_NAME).write_text(
        '[app]\nname = "a"\nversion = "1"\ngui = true\n[linux]\ninput = "prebuilt"\nprebuilt = "out/a"\n', encoding="utf-8")
    p = pipeline.Project.open(tmp_path, log=lambda _: None)
    stage = pipeline.build(p)
    assert (stage / "usr/bin/a").exists()
    assert (stage / "usr/share/applications/a.desktop").exists()


def test_missing_package_is_failure():
    r = pipeline.TargetResult("x", None)
    assert not r.ok
