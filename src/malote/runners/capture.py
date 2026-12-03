"""Partes da captura de tela e do passo ldd que não dependem de contêiner."""
from __future__ import annotations

import re
import shlex
from collections.abc import Collection
from dataclasses import dataclass

from pathlib import Path

from ..manifest import ACTION_RE, INITIAL_SCREEN, Fixture, Screen, SerialSection

BUTTONS = {"click": "click 1", "dclick": "click --repeat 2 1", "rclick": "click 3"}
ACTION_PAUSE = 0.3  # deixa a interface reagir entre uma ação e outra


def action_shell(action: str) -> tuple[str, float]:
    """Traduz uma ação de [[test.screens]] em comando sh e devolve quanto tempo ela espera."""
    m = ACTION_RE.fullmatch(action)
    if m is None:
        raise ValueError(f"ação inválida: {action!r}")
    if m["verb"]:
        return f"xdotool mousemove --sync {m['x']} {m['y']} {BUTTONS[m['verb']]}; sleep {ACTION_PAUSE}", ACTION_PAUSE
    if m["key"]:
        keys = " ".join(shlex.quote(k) for k in m["keys"].split())
        return f"xdotool key --clearmodifiers {keys}; sleep {ACTION_PAUSE}", ACTION_PAUSE
    if m["type"]:
        return f"xdotool type --delay 20 -- {shlex.quote(m['text'])}; sleep {ACTION_PAUSE}", ACTION_PAUSE + 0.02 * len(m["text"])
    return f"sleep {m['secs']}", float(m["secs"])


@dataclass
class Session:
    """Uma execução do app: argumentos extras, script sourced pelo capture.sh e as telas que ele grava."""
    args: str | None
    script: str
    seconds: float  # tempo que as ações levam
    screens: list[str]

    def command(self, launch: str) -> str:
        if not self.args:
            return launch
        return launch + " " + " ".join(shlex.quote(a) for a in shlex.split(self.args))


def _steps(screen: Screen) -> tuple[list[str], float]:
    lines, secs = [], 0.0
    for a in screen.actions:
        cmd, t = action_shell(a)
        lines.append(cmd)
        secs += t + 1  # folga para o próprio xdotool
    return [*lines, f"shot {screen.name}"], secs


def sessions(screens: list[Screen]) -> list[Session]:
    """Tela inicial e telas sem args numa execução só, em sequência; cada tela com args numa execução própria."""
    lines, secs, names = [f"shot {INITIAL_SCREEN}"], 0.0, [INITIAL_SCREEN]
    own: list[Session] = []
    for s in screens:
        steps, t = _steps(s)
        if s.args:
            own.append(Session(s.args, "\n".join(steps) + "\n", t, [s.name]))
        else:
            lines += steps
            secs += t
            names.append(s.name)
    return [Session(None, "\n".join(lines) + "\n", secs, names), *own]


def locale_slug(locale: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", locale).strip("-")


def shot_file(target: str, locale: str, screen: str, display: str = "x11") -> str:
    prefix = "" if display == "x11" else f"{display}--"
    return f"{target}--{prefix}{locale_slug(locale)}--{screen}.png"


def capture_command(display: str, size: str, wait: float, out: str, locale: str, plan_file: str, cmd: str) -> str:
    q = shlex.quote
    if display == "wayland":
        return f"sh /tmp/capture-wayland.sh {wait} {q(out)} {q(locale)} {q(plan_file)} {q(cmd)}"
    return f"sh /tmp/capture.sh {size} {wait} {q(out)} {q(locale)} {q(plan_file)} {q(cmd)}"


FROZEN_RE = re.compile(r"^MALOTE_FROZEN screen=(?P<screen>\S+)", re.MULTILINE)
STACK_RE = re.compile(r"MALOTE_STACK_BEGIN\n(?P<stack>.*?)MALOTE_STACK_END", re.DOTALL)


def parse_freeze(output: str) -> tuple[str, str] | None:
    """(tela, pilha) quando a captura parou porque o app não respondeu ao ping."""
    m = FROZEN_RE.search(output)
    if not m:
        return None
    s = STACK_RE.search(output, m.end())
    return m["screen"], (s["stack"].strip() if s else "")


PRINT_RE = re.compile(r"^MALOTE_PRINT pages=(?P<pages>\S+) bytes=(?P<bytes>\d+)", re.MULTILINE)


def parse_print(output: str) -> dict | None:
    m = PRINT_RE.search(output)
    if not m:
        return None
    return {"pages": int(m["pages"]) if m["pages"].isdigit() else None, "bytes": int(m["bytes"])}


# --- fixtures e porta serial ---

def serial_command(serial: SerialSection) -> str:
    """socat que cria o pty `device` quando a fixture conecta na porta TCP local."""
    return (
        f"setsid nohup socat -d -d tcp-listen:{serial.port},reuseaddr,bind=127.0.0.1 "
        f"pty,raw,echo=0,mode=666,link={shlex.quote(serial.device)} >/tmp/malote-serial.log 2>&1 &"
    )


def fixture_env(fx: Fixture, serial: SerialSection | None) -> dict[str, str]:
    env = dict(fx.env)
    if serial:
        env.setdefault("MALOTE_SERIAL_HOST", "127.0.0.1")
        env.setdefault("MALOTE_SERIAL_PORT", str(serial.port))
        env.setdefault("MALOTE_SERIAL_DEVICE", serial.device)
    return env


def local_fixture_command(fx: Fixture, serial: SerialSection | None) -> str:
    """Fixture sem image: processo em segundo plano no contêiner de teste; imprime o pid."""
    env = " ".join(f"{k}={shlex.quote(v)}" for k, v in fixture_env(fx, serial).items())
    log = f"/tmp/malote-fixture-{fx.name}.log"
    return f"{env + ' ' if env else ''}setsid nohup sh -c {shlex.quote(fx.command)} >{log} 2>&1 & echo $!"


def container_fixture_args(fx: Fixture, serial: SerialSection | None, test_container: str,
                           project: Path | None, label: str) -> list[str]:
    """Argumentos de `podman run` para a fixture com image, na rede do contêiner de teste."""
    args = ["run", "-d", "--label", label, "--network", f"container:{test_container}",
            "--security-opt", "label=disable"]
    if fx.mount:
        if project is None:
            raise ValueError("fixture.mount precisa do diretório do projeto")
        src = (project / fx.mount).resolve()
        if not src.is_dir():
            raise FileNotFoundError(f"fixture {fx.name}: pasta {src} não existe")
        args += ["-v", f"{src}:/fixture:ro", "-w", "/fixture"]
    for k, v in fixture_env(fx, serial).items():
        args += ["-e", f"{k}={v}"]
    return [*args, "--entrypoint", "sh", fx.image, "-c", fx.command]


LDD_MISSING = re.compile(r"^(?P<file>.*?):\s+(?P<soname>\S+) => not found")


FONT_FAMILIES = ["sans-serif", "serif", "monospace"]


def fc_match_command(families: list[str]) -> str:
    """Uma linha "família<TAB>fonte escolhida (arquivo)" por família."""
    fmt = shlex.quote("%{family[0]} (%{file})")
    return "; ".join(
        f"printf '%s\\t' {shlex.quote(f)}; fc-match -f {fmt} {shlex.quote(f)} 2>&1; echo" for f in families
    )


def parse_fc_match(output: str) -> dict[str, str]:
    out = {}
    for line in output.splitlines():
        family, sep, match = line.partition("\t")
        if sep and match.strip():
            out[family] = match.strip()
    return out


def font_differences(fonts: dict[str, str], reference: dict[str, str]) -> list[str]:
    return [f"{fam}: {fonts[fam]} ≠ {reference[fam]}" for fam in fonts
            if fam in reference and _font_name(fonts[fam]) != _font_name(reference[fam])]


def _font_name(match: str) -> str:
    return match.split(" (", 1)[0]


def filter_ldd(output: str, ignore: Collection[str]) -> tuple[list[str], list[str]]:
    """Separa as linhas "not found" do ldd entre faltantes e opcionais (deps.optional e .ignore do formato)."""
    missing, ignored = [], []
    for line in output.splitlines():
        if not line.strip():
            continue
        m = LDD_MISSING.match(line)
        (ignored if m and m["soname"] in ignore else missing).append(line.strip())
    return missing, ignored
