import pytest

from malote import adapters
from malote.manifest import Manifest


@pytest.mark.parametrize("files,expected", [
    (["Cargo.toml"], "rust"),
    (["go.mod"], "go"),
    (["CMakeLists.txt"], "cmake"),
    (["meson.build"], "meson"),
    (["pubspec.yaml"], "flutter"),
    (["App.csproj"], "dotnet"),
    (["pom.xml"], "java"),
    (["build.gradle.kts"], "java"),
    (["pyproject.toml"], "python"),
    (["Cargo.toml", "pyproject.toml"], "rust"),  # maturin/pyo3: rust ganha
])
def test_detect(tmp_path, files, expected):
    for f in files:
        (tmp_path / f).touch()
    assert adapters.resolve(tmp_path, "auto").name == expected


def test_nothing_detected(tmp_path):
    with pytest.raises(ValueError):
        adapters.resolve(tmp_path, "auto")


def test_explicit_and_unknown(tmp_path):
    assert adapters.resolve(tmp_path, "go").name == "go"
    with pytest.raises(ValueError):
        adapters.resolve(tmp_path, "cobol")


@pytest.mark.parametrize("adapter", list(adapters.BY_NAME.values()), ids=lambda a: a.name)
def test_scripts_and_builders(adapter):
    m = Manifest.model_validate({"app": {"name": "demo", "version": "1"}})
    script = adapter.build_script(m)
    assert "$DESTDIR" in script
    assert adapter.containerfile().startswith("FROM ")


def test_launcher_points_to_lib():
    m = Manifest.model_validate({"app": {"name": "demo", "version": "1", "binary": "Demo"}})
    script = adapters.BY_NAME["dotnet"].build_script(m)
    assert "/usr/lib/demo/Demo" in script and "$DESTDIR/usr/bin/Demo" in script
