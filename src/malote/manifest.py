from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MANIFEST_NAME = "malote.toml"

Format = Literal["deb", "rpm", "archlinux", "apk"]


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


class TargetsSection(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    names: list[str] = Field(default_factory=lambda: ["debian-12", "fedora-44"], alias="list")
    reference: str | None = None
    parallel: int = 3

    @property
    def reference_target(self) -> str:
        return self.reference or self.names[0]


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
list = ["debian-12", "debian-13", "ubuntu-24.04", "fedora-44", "opensuse-tw", "arch"]
reference = "debian-12"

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
