from __future__ import annotations

import re
import shlex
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
    # globs relativos ao prebuilt que não entram no pacote (ex.: "instalar.sh")
    exclude: list[str] = Field(default_factory=list)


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


INITIAL_SCREEN = "inicial"

# ações de [[test.screens]]; viram comandos xdotool na captura
ACTION_RE = re.compile(
    r"(?P<verb>click|dclick|rclick) (?P<x>\d+) (?P<y>\d+)"
    r"|(?P<key>key) (?P<keys>[A-Za-z0-9_+ ]+)"
    r"|(?P<type>type) (?P<text>.+)"
    r"|(?P<wait>wait) (?P<secs>\d+(\.\d+)?)"
)


class Screen(BaseModel):
    name: str
    actions: list[str] = Field(default_factory=list)
    # com args, a tela é capturada numa execução própria do app: comando + args, depois as ações
    args: str | None = None

    @field_validator("args")
    @classmethod
    def _valid_args(cls, v: str | None) -> str | None:
        if v is not None:
            try:
                shlex.split(v)
            except ValueError as e:
                raise ValueError(f"args inválido: {e}") from None
        return v

    @field_validator("name")
    @classmethod
    def _valid_name(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", v) or v == INITIAL_SCREEN:
            raise ValueError(f"nome de tela deve ser [a-z0-9_-] e diferente de {INITIAL_SCREEN!r}")
        return v

    @field_validator("actions")
    @classmethod
    def _valid_actions(cls, v: list[str]) -> list[str]:
        for a in v:
            if not ACTION_RE.fullmatch(a):
                raise ValueError(
                    f"ação inválida: {a!r} (use 'click X Y', 'dclick X Y', 'rclick X Y', 'key ctrl+s', "
                    "'type texto' ou 'wait 1.5')"
                )
        return v

    @property
    def x11_only(self) -> bool:
        """Cliques e teclas usam xdotool, que não existe em Wayland; só `wait` funciona lá."""
        return any(not a.startswith("wait ") for a in self.actions)


Display = Literal["x11", "wayland"]


class PrintSection(BaseModel):
    # comando que imprime (ex.: "meuapp --imprimir relatorio"); a impressora padrão grava PDF
    command: str
    timeout: float = 60.0


class Fixture(BaseModel):
    """Processo ou contêiner que sobe antes do app (simulador de equipamento, API falsa) e desce depois."""
    name: str
    command: str
    # sem image, roda dentro do contêiner de teste; com image, num contêiner próprio na mesma rede
    image: str | None = None
    mount: str | None = None  # pasta do projeto montada em /fixture (só com image)
    env: dict[str, str] = Field(default_factory=dict)
    wait: float = 1.0  # segundos antes de checar se a fixture está de pé
    ready: str | None = None  # comando no contêiner de teste que só passa quando a fixture está pronta

    @field_validator("name")
    @classmethod
    def _valid_name(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", v):
            raise ValueError("nome de fixture deve ser [a-z0-9_-]")
        return v

    @model_validator(mode="after")
    def _mount_needs_image(self):
        if self.mount and not self.image:
            raise ValueError("fixture.mount só vale com fixture.image (sem image, a fixture roda no alvo)")
        return self


class SerialSection(BaseModel):
    """Porta serial virtual: um pty com o nome que o app procura, ligado a uma porta TCP local para a fixture."""
    device: str = "/dev/ttyUSB0"
    port: int = 7000

    @field_validator("device")
    @classmethod
    def _valid_device(cls, v: str) -> str:
        if not re.fullmatch(r"/dev/[A-Za-z0-9_./-]+", v) or ".." in v:
            raise ValueError("serial.device deve ser um caminho em /dev, ex. /dev/ttyUSB0")
        return v


class TestSection(BaseModel):
    smoke: list[str] = Field(default_factory=list)
    startup_wait: float = 5.0
    screenshot_size: str = "1280x800"
    ssim_threshold: float = 0.97
    mask: list[Mask] = Field(default_factory=list)
    # a tela é capturada em cada locale; o primeiro é o padrão
    locales: list[str] = Field(default_factory=lambda: ["C.UTF-8"])
    # telas além da inicial, capturadas em sequência na mesma execução do app
    screens: list[Screen] = Field(default_factory=list)
    # famílias consultadas com fc-match em cada alvo, além de sans-serif, serif e monospace
    fonts: list[str] = Field(default_factory=list)
    # servidores gráficos da captura: x11 (Xvfb + openbox) e/ou wayland (cage headless)
    displays: list[Display] = Field(default_factory=lambda: ["x11"])
    print: PrintSection | None = None
    fixtures: list[Fixture] = Field(default_factory=list)
    serial: SerialSection | None = None
    # antes de cada captura, as janelas precisam responder ao _NET_WM_PING neste tempo (0 desliga)
    freeze_timeout: float = 5.0
    # sobe o IBus na sessão D-Bus do app, como num desktop (onde moram muitos travamentos de toolkit)
    ibus: bool = False

    @field_validator("displays")
    @classmethod
    def _displays(cls, v: list[str]) -> list[str]:
        if not v or len(set(v)) != len(v):
            raise ValueError("test.displays precisa de x11 e/ou wayland, sem repetir")
        return v

    @field_validator("fixtures")
    @classmethod
    def _unique_fixtures(cls, v: list[Fixture]) -> list[Fixture]:
        names = [f.name for f in v]
        if len(set(names)) != len(names):
            raise ValueError("test.fixtures tem nome repetido")
        return v

    @field_validator("screenshot_size")
    @classmethod
    def _size(cls, v: str) -> str:
        if not re.fullmatch(r"\d+x\d+", v):
            raise ValueError("screenshot_size deve ser LARGURAxALTURA, ex. 1280x800")
        return v

    @field_validator("locales")
    @classmethod
    def _locales(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("test.locales precisa de pelo menos um locale")
        for loc in v:
            if not re.fullmatch(r"C|POSIX|C\.UTF-8|[a-z]{2,3}(_[A-Z]{2})?(\.[A-Za-z0-9-]+)?(@[a-z]+)?", loc):
                raise ValueError(f"locale inválido: {loc!r} (ex.: pt_BR.UTF-8)")
        if len(set(v)) != len(v):
            raise ValueError("test.locales tem locale repetido")
        return v

    @field_validator("screens")
    @classmethod
    def _unique_screens(cls, v: list[Screen]) -> list[Screen]:
        names = [s.name for s in v]
        if len(set(names)) != len(names):
            raise ValueError("test.screens tem nome repetido")
        return v

    @property
    def screen_names(self) -> list[str]:
        return [INITIAL_SCREEN, *(s.name for s in self.screens)]

    def screens_for(self, display: str) -> list[Screen]:
        return [s for s in self.screens if display == "x11" or not s.x11_only]


class DepsOverride(BaseModel):
    extra: list[str] = Field(default_factory=list)
    ignore: list[str] = Field(default_factory=list)


class DepsSection(BaseModel):
    auto: bool = True
    # sonames (ou nomes de bibliotecas de runtime, ex. "icu") opcionais em todos os formatos:
    # não viram dependência e não reprovam o ldd
    optional: list[str] = Field(default_factory=list)
    # chave = formato (deb, rpm, archlinux, apk): um mesmo .deb serve Debian e Ubuntu
    overrides: dict[str, DepsOverride] = Field(default_factory=dict)

    def ignored(self, fmt: str) -> set[str]:
        override = self.overrides.get(fmt)
        return set(self.optional) | set(override.ignore if override else [])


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
# a tela é capturada em cada locale (o primeiro é o padrão)
locales = ["C.UTF-8"]

# Telas além da inicial: ações em sequência e captura no fim de cada tela.
# Ações: click X Y, dclick X Y, rclick X Y, key ctrl+s, type texto, wait 1.5
# [[test.screens]]
# name = "sobre"
# actions = ["key F1", "wait 1"]

# Capturar também em Wayland (cage headless), ao lado do X11:
# displays = ["x11", "wayland"]
# Antes de cada captura, as janelas precisam responder ao _NET_WM_PING (0 desliga):
# freeze_timeout = 5
# IBus na sessão D-Bus do app, como num desktop:
# ibus = true

# Impressão: o comando imprime na impressora virtual PDF (CUPS + cups-pdf)
# [test.print]
# command = "meuapp --imprimir exemplo.xml"

# Simulador/servidor que sobe antes do app (processo no alvo ou contêiner na mesma rede)
# [[test.fixtures]]
# name = "equipamento"
# image = "docker.io/library/python:3.13-slim"
# mount = "simulador"
# command = "python simulador.py"
# Porta serial virtual: o app abre device, a fixture conecta em 127.0.0.1:port
# [test.serial]
# device = "/dev/ttyUSB0"
# port = 7000

# Regiões ignoradas na comparação de telas
# [[test.mask]]
# x = 0
# y = 0
# w = 200
# h = 30

# Dependências que o app carrega via dlopen e não aparecem no ELF
# (.NET: ICU e OpenSSL já são detectados; ignore = ["icu"] desliga um deles):
# [deps.overrides.deb]
# extra = ["libx11-6"]
# [deps.overrides.rpm]
# extra = ["libX11.so.6()(64bit)"]
"""
