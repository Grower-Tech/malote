from __future__ import annotations

from dataclasses import dataclass
from importlib import resources


@dataclass(frozen=True)
class Family:
    name: str
    format: str
    install: str  # {pkg} = caminho do pacote no contêiner
    remove: str  # {name}
    list_files: str  # {name}
    # consulta soname -> pacote; None quando o formato aceita soname direto como dependência
    resolve: str | None = None
    # padrão de soname -> pacote, para bibliotecas abertas com dlopen ({regex} ERE, {glob})
    resolve_pattern: str | None = None


DEBIAN = Family(
    "debian", "deb",
    install="apt-get install -y --no-install-recommends {pkg}",
    remove="apt-get purge -y {name}",
    list_files="dpkg -L {name}",
    resolve=r"apt-file search -l -x '^/(usr/)?lib/(x86_64-linux-gnu/)?{soname_re}$'",
    resolve_pattern=r"apt-file search -l -x '^/(usr/)?lib/(x86_64-linux-gnu/)?{regex}$'",
)
FEDORA = Family(
    "fedora", "rpm",
    install="dnf install -y {pkg}",
    remove="dnf remove -y {name}",
    list_files="rpm -ql {name}",
    resolve_pattern=r"dnf -q repoquery --whatprovides '{glob}' --qf '%{{name}}\n'",
)
OPENSUSE = Family(
    "opensuse", "rpm",
    install="zypper --non-interactive --no-gpg-checks install --allow-unsigned-rpm {pkg}",
    remove="zypper --non-interactive remove {name}",
    list_files="rpm -ql {name}",
    # a saída do zypper é uma tabela "S | Name | Summary | Type": pega a coluna Name
    resolve_pattern=(
        "zypper -q --no-refresh search --provides -t package '{glob}'"
        " | awk -F'|' 'NF >= 4 && $2 !~ /Name/ {{ gsub(/ /, \"\", $2); print $2 }}'"
    ),
)
ARCH = Family(
    "arch", "archlinux",
    install="pacman -U --noconfirm {pkg}",
    remove="pacman -Rns --noconfirm {name}",
    list_files="pacman -Qlq {name}",
    resolve="pacman -Fq usr/lib/{soname}",
    resolve_pattern="pacman -Fqx '^usr/lib/{regex}$'",
)
ALPINE = Family(
    "alpine", "apk",
    install="apk add --allow-untrusted {pkg}",
    remove="apk del {name}",
    list_files="apk info -L {name}",
)


@dataclass(frozen=True)
class Target:
    name: str
    base: str
    family: Family
    libc: str = "glibc"
    platform: str = "linux"
    runner: str = "podman"

    @property
    def format(self) -> str:
        return self.family.format

    def containerfile(self) -> str:
        tpl = resources.files("malote.images.targets").joinpath(f"{self.family.name}.Containerfile").read_text(encoding="utf-8")
        return tpl.replace("{{BASE}}", self.base)


TARGETS: dict[str, Target] = {t.name: t for t in [
    Target("debian-12", "docker.io/library/debian:12", DEBIAN),
    Target("debian-13", "docker.io/library/debian:13", DEBIAN),
    Target("ubuntu-24.04", "docker.io/library/ubuntu:24.04", DEBIAN),
    Target("ubuntu-26.04", "docker.io/library/ubuntu:26.04", DEBIAN),
    Target("fedora-44", "registry.fedoraproject.org/fedora:44", FEDORA),
    Target("opensuse-tw", "docker.io/opensuse/tumbleweed:latest", OPENSUSE),
    Target("arch", "docker.io/library/archlinux:latest", ARCH),
    Target("alpine-3", "docker.io/library/alpine:3", ALPINE, libc="musl"),
]}


def for_platform(platform: str) -> list[Target]:
    return [t for t in TARGETS.values() if t.platform == platform]


def get(name: str) -> Target:
    try:
        return TARGETS[name]
    except KeyError:
        raise KeyError(f"alvo desconhecido: {name} (disponíveis: {', '.join(TARGETS)})") from None
