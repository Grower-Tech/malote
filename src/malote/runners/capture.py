"""Partes da captura de tela e do passo ldd que não dependem de contêiner."""
from __future__ import annotations

import re
import shlex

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


def plan(screens: list[Screen]) -> tuple[str, float]:
    """Script sourced pelo capture.sh e o tempo que as ações levam."""
    lines, secs = [f"shot {INITIAL_SCREEN}"], 0.0
    for s in screens:
        for a in s.actions:
            cmd, t = action_shell(a)
            lines.append(cmd)
            secs += t + 1  # folga para o próprio xdotool
        lines.append(f"shot {s.name}")
    return "\n".join(lines) + "\n", secs


def locale_slug(locale: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", locale).strip("-")


def shot_file(target: str, locale: str, screen: str) -> str:
    return f"{target}--{locale_slug(locale)}--{screen}.png"


LDD_MISSING = re.compile(r"^(?P<file>.*?):\s+(?P<soname>\S+) => not found")


def filter_ldd(output: str, ignore: list[str]) -> tuple[list[str], list[str]]:
    """Separa as linhas "not found" do ldd entre faltantes e ignoradas por deps.overrides.<fmt>.ignore."""
    missing, ignored = [], []
    for line in output.splitlines():
        if not line.strip():
            continue
        m = LDD_MISSING.match(line)
        (ignored if m and m["soname"] in ignore else missing).append(line.strip())
    return missing, ignored
