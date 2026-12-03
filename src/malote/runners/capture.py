"""Partes da captura de tela e do passo ldd que não dependem de contêiner."""
from __future__ import annotations

import re
import shlex
from collections.abc import Collection
from dataclasses import dataclass

from ..manifest import ACTION_RE, INITIAL_SCREEN, Screen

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


def shot_file(target: str, locale: str, screen: str) -> str:
    return f"{target}--{locale_slug(locale)}--{screen}.png"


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
