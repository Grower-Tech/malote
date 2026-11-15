import pytest
from pydantic import ValidationError

from malote import manifest


def write(tmp_path, text):
    (tmp_path / manifest.MANIFEST_NAME).write_text(text, encoding="utf-8")
    return tmp_path


def test_minimal(tmp_path):
    m = manifest.load(write(tmp_path, '[app]\nname = "foo"\nversion = "1.0"\n'))
    assert m.app.exe == "foo"
    assert m.app.platforms == ["linux"]
    assert m.targets.for_platform("linux") == ["debian-12", "fedora-44"]
    assert m.targets.reference_for("linux") == "debian-12"
    assert m.linux.input == "source"
    assert m.formats.enabled == ["deb", "rpm", "archlinux"]


def test_targets_alias(tmp_path):
    m = manifest.load(write(tmp_path, '[app]\nname = "foo"\nversion = "1"\n[targets]\nlist = ["arch"]\n'))
    assert m.targets.for_platform("linux") == ["arch"]
    assert m.targets.reference_for("linux") == "arch"


def test_targets_per_platform(tmp_path):
    m = manifest.load(write(tmp_path, """
[app]
name = "foo"
version = "1"
platforms = ["linux", "windows", "macos"]
[targets]
linux = ["arch", "fedora-44"]
reference = { linux = "fedora-44" }
"""))
    assert m.targets.for_platform("linux") == ["arch", "fedora-44"]
    assert m.targets.reference_for("linux") == "fedora-44"
    assert m.targets.for_platform("windows") == ["windows"]
    assert m.targets.reference_for("macos") == "macos"


def test_list_and_linux_conflict(tmp_path):
    with pytest.raises(ValidationError):
        manifest.load(write(tmp_path, '[app]\nname = "a"\nversion = "1"\n[targets]\nlist = ["arch"]\nlinux = ["arch"]\n'))


def test_prebuilt_requires_path(tmp_path):
    with pytest.raises(ValidationError):
        manifest.load(write(tmp_path, '[app]\nname = "a"\nversion = "1"\n[linux]\ninput = "prebuilt"\n'))
    m = manifest.load(write(tmp_path, '[app]\nname = "a"\nversion = "1"\n[windows]\ninput = "prebuilt"\nprebuilt = "out"\n'))
    assert m.platform("windows").prebuilt == "out"


def test_template_is_valid(tmp_path):
    m = manifest.load(write(tmp_path, manifest.TEMPLATE.format(name="x", adapter="rust", gui="true")))
    assert m.app.gui and m.app.adapter == "rust"


@pytest.mark.parametrize("bad", ["Foo", "foo bar", "_foo"])
def test_invalid_name(tmp_path, bad):
    with pytest.raises(ValidationError):
        manifest.load(write(tmp_path, f'[app]\nname = "{bad}"\nversion = "1"\n'))


def test_invalid_size(tmp_path):
    with pytest.raises(ValidationError):
        manifest.load(write(tmp_path, '[app]\nname = "a"\nversion = "1"\n[test]\nscreenshot_size = "big"\n'))


def test_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        manifest.load(tmp_path)
