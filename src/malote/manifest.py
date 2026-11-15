from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MANIFEST_NAME = "malote.toml"

Format = Literal["deb", "rpm", "archlinux", "apk"]
Platform = Literal["linux", "windows", "macos"]
DEFAULT_LINUX_TARGETS = ["debian-12", "fedora-44"]


class AppSection(BaseModel):
    name: str
    version: str
    summary: str = ""
    description: str = ""
    license: str = "MIT"
    maintainer: str = "Unknown <unknown@example.com>"
    homepage: str = ""
    adapter: str = "auto"
    gui: bool = False
    binary: str | None = None
    icon: str | None = None
    categories: list[str] = Field(default_factory=lambda: ["Utility"])
    platforms: list[Platform] = Field(default_factory=lambda: ["linux"])

    @field_validator("name")
    @classmethod
    def _valid_name(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.\-]*", v):
            raise ValueError("name deve ser minúsculo, só [a-z0-9+.-] (regra comum a deb/rpm)")
        return v

    @property
    def exe(self) -> str:
        return self.binary or self.name


class FormatsSection(BaseModel):
    enabled: list[Format] = Field(default_factory=lambda: ["deb", "rpm", "archlinux"])


class PlatformInput(BaseModel):
    input: Literal["source", "prebuilt"] = "source"
    prebuilt: str | None = None  # relativo ao projeto

    @model_validator(mode="after")
    def _prebuilt_path(self):
        if self.input == "prebuilt" and not self.prebuilt:
            raise ValueError('input = "prebuilt" exige o campo prebuilt com o caminho do build')
        return self


class LinuxSection(PlatformInput):
    pass


class WindowsSection(PlatformInput):
    formats: list[Literal["msi", "zip"]] = Field(default_factory=lambda: ["msi", "zip"])
    publisher: str = ""
    upgrade_code: str | None = None
    icon: str | None = None


class MacSection(PlatformInput):
    bundle_id: str | None = None
    icon: str | None = None
    min_version: str = "12.0"


class TargetsSection(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    # `list` é o formato antigo, equivalente a `linux`
    names: list[str] | None = Field(None, alias="list")
    linux: list[str] | None = None
    windows: list[str] = Field(default_factory=lambda: ["windows"])
    macos: list[str] = Field(default_factory=lambda: ["macos"])
    reference: str | dict[str, str] | None = None
    parallel: int = 3

    @model_validator(mode="after")
    def _one_linux_list(self):
        if self.names is not None and self.linux is not None:
            raise ValueError("use targets.linux ou targets.list, não os dois")
        return self

    def for_platform(self, platform: str) -> list[str]:
        if platform == "linux":
            return self.linux or self.names or list(DEFAULT_LINUX_TARGETS)
        return list(getattr(self, platform))

    def reference_for(self, platform: str) -> str | None:
        if isinstance(self.reference, dict):
            ref = self.reference.get(platform)
        else:
            ref = self.reference if platform == "linux" else None
        targets = self.for_platform(platform)
        return ref or (targets[0] if targets else None)


class Mask(BaseModel):
    x: int
    y: int
    w: int
    h: int


class TestSection(BaseModel):
    smoke: list[str] = Field(default_factory=list)
    startup_wait: float = 5.0
    screenshot_size: str = "1280x800"
    ssim_threshold: float = 0.97
    mask: list[Mask] = Field(default_factory=list)

    @field_validator("screenshot_size")
    @classmethod
    def _size(cls, v: str) -> str:
        if not re.fullmatch(r"\d+x\d+", v):
            raise ValueError("screenshot_size deve ser LARGURAxALTURA, ex. 1280x800")
        return v


class DepsOverride(BaseModel):
    extra: list[str] = Field(default_factory=list)
    ignore: list[str] = Field(default_factory=list)


class DepsSection(BaseModel):
    auto: bool = True
    # chave = formato (deb, rpm, archlinux, apk): um mesmo .deb serve Debian e Ubuntu
    overrides: dict[str, DepsOverride] = Field(default_factory=dict)


class BuildSection(BaseModel):
    image: str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    pre: list[str] = Field(default_factory=list)
    command: list[str] | None = None
    entry: str | None = None  # script de entrada (adapter python)


class Manifest(BaseModel):
    app: AppSection
    formats: FormatsSection = Field(default_factory=FormatsSection)
    targets: TargetsSection = Field(default_factory=TargetsSection)
    test: TestSection = Field(default_factory=TestSection)
    deps: DepsSection = Field(default_factory=DepsSection)
    build: BuildSection = Field(default_factory=BuildSection)
    linux: LinuxSection = Field(default_factory=LinuxSection)
    windows: WindowsSection = Field(default_factory=WindowsSection)
    macos: MacSection = Field(default_factory=MacSection)

    def platform(self, name: str) -> PlatformInput:
        return getattr(self, name)


def load(project_dir: Path) -> Manifest:
    path = project_dir / MANIFEST_NAME
    if not path.exists():
        raise FileNotFoundError(f"{path} não encontrado (rode `malote init`)")
    with path.open("rb") as f:
        return Manifest.model_validate(tomllib.load(f))


TEMPLATE = """\
[app]
name = "{name}"
version = "0.1.0"
summary = "Descrição curta"
license = "MIT"
maintainer = "Seu Nome <voce@example.com>"
adapter = "{adapter}"
gui = {gui}

[formats]
enabled = ["deb", "rpm", "archlinux"]

[targets]
linux = ["debian-12", "debian-13", "ubuntu-24.04", "fedora-44", "opensuse-tw", "arch"]
reference = "debian-12"

# Build pronto em vez de compilar: binário, pasta do app ou raiz FHS (com usr/)
# [linux]
# input = "prebuilt"
# prebuilt = "build/release"

[test]
smoke = []
startup_wait = 5
screenshot_size = "1280x800"
ssim_threshold = 0.97

# Regiões ignoradas na comparação de telas
# [[test.mask]]
# x = 0
# y = 0
# w = 200
# h = 30

# Dependências que o app carrega via dlopen e não aparecem no ELF:
# [deps.overrides.deb]
# extra = ["libx11-6"]
# [deps.overrides.rpm]
# extra = ["libX11.so.6()(64bit)"]
"""
