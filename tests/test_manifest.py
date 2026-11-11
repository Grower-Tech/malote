import pytest
from pydantic import ValidationError

from malote import manifest


def write(tmp_path, text):
    (tmp_path / manifest.MANIFEST_NAME).write_text(text)
    return tmp_path


def test_minimal(tmp_path):
    m = manifest.load(write(tmp_path, '[app]\nname = "foo"\nversion = "1.0"\n'))
    assert m.app.exe == "foo"
    assert m.targets.reference_target == m.targets.names[0]
    assert m.formats.enabled == ["deb", "rpm", "archlinux"]


def test_targets_alias(tmp_path):
    m = manifest.load(write(tmp_path, '[app]\nname = "foo"\nversion = "1"\n[targets]\nlist = ["arch"]\n'))
    assert m.targets.names == ["arch"]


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
