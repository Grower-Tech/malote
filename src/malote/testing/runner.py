from __future__ import annotations

import shlex
import time
from dataclasses import asdict, dataclass, field
from importlib import resources
from pathlib import Path

from .. import podman
from ..manifest import Manifest
from ..targets.registry import Target


@dataclass
class Step:
    name: str
    status: str  # ok | fail | skip
    log: str = ""
    seconds: float = 0.0


@dataclass
class TargetResult:
    target: str
    package: str | None
    steps: list[Step] = field(default_factory=list)
    screenshot: str | None = None
    visual: dict | None = None

    @property
    def ok(self) -> bool:
        return all(s.status != "fail" for s in self.steps)

    def to_dict(self) -> dict:
        return asdict(self) | {"ok": self.ok}


class _Steps:
    def __init__(self, result: TargetResult):
        self.result = result

    def run(self, name: str, fn) -> bool:
        t0 = time.monotonic()
        try:
            status, log = fn()
        except Exception as e:  # um passo quebrado não pode derrubar a matriz inteira
            status, log = "fail", f"{type(e).__name__}: {e}"
        self.result.steps.append(Step(name, status, log.strip(), round(time.monotonic() - t0, 2)))
        return status != "fail"

    def skip(self, *names: str, reason: str) -> None:
        for n in names:
            self.result.steps.append(Step(n, "skip", reason))


def _check(r: podman.Result) -> tuple[str, str]:
    return ("ok" if r.ok else "fail"), r.output


def run_target(
    target: Target, image: str, pkg: Path, m: Manifest, launch_cmd: str, shots_dir: Path
) -> TargetResult:
    result = TargetResult(target.name, pkg.name)
    steps = _Steps(result)
    fam = target.family
    name, exe = m.app.name, m.app.exe
    after_install = ["binário", "ldd", "desktop", "smoke", "tela", "remoção"]

    with podman.Container(image, f"malote-test-{target.name}") as c:
        remote_pkg = f"/tmp/{pkg.name}"
        c.copy_in(pkg, remote_pkg)

        if not steps.run("instalação", lambda: _check(c.exec(fam.install.format(pkg=remote_pkg), timeout=900))):
            steps.skip(*after_install, reason="instalação falhou")
            return result

        c.exec(f"{fam.list_files.format(name=name)} | while read -r f; do [ -f \"$f\" ] && echo \"$f\"; done > /tmp/files.txt")

        steps.run("binário", lambda: _check(c.exec(f"command -v {shlex.quote(exe)}")))

        def ldd():
            r = c.exec('while read -r f; do ldd "$f" 2>/dev/null | grep "not found" | sed "s|^|$f: |"; done < /tmp/files.txt')
            return ("fail", r.stdout) if r.stdout.strip() else ("ok", "nenhuma biblioteca faltando")
        steps.run("ldd", ldd)

        def desktop():
            r = c.exec("grep '\\.desktop$' /tmp/files.txt")
            files = r.stdout.split()
            if not files:
                return ("fail", "app gui sem .desktop") if m.app.gui else ("skip", "sem .desktop")
            return _check(c.exec("desktop-file-validate " + " ".join(map(shlex.quote, files))))
        steps.run("desktop", desktop)

        def smoke():
            logs, status = [], "ok"
            for cmd in m.test.smoke:
                r = c.exec(f"timeout 60 sh -c {shlex.quote(cmd)}", timeout=90)
                logs.append(f"$ {cmd}  (código {r.returncode})\n{r.output}")
                status = status if r.ok else "fail"
            return status, "\n\n".join(logs)
        if m.test.smoke:
            steps.run("smoke", smoke)
        else:
            steps.skip("smoke", reason="nenhum comando em test.smoke")

        def screen():
            with resources.as_file(resources.files("malote.testing.in_container") / "capture.sh") as script:
                c.copy_in(script, "/tmp/capture.sh")
            r = c.exec(
                f"sh /tmp/capture.sh {m.test.screenshot_size} {m.test.startup_wait} /tmp/shot.png {shlex.quote(launch_cmd)}",
                timeout=m.test.startup_wait + 120,
            )
            if not r.ok:
                return "fail", r.output
            dest = shots_dir / f"{target.name}.png"
            if not c.copy_out("/tmp/shot.png", dest):
                return "fail", "screenshot não foi gerado\n" + r.output
            result.screenshot = dest.name
            return "ok", r.output
        if m.app.gui:
            steps.run("tela", screen)
        else:
            steps.skip("tela", reason="app.gui = false")

        def remove():
            r = c.exec(fam.remove.format(name=name), timeout=600)
            if not r.ok:
                return "fail", r.output
            left = c.exec('while read -r f; do [ -e "$f" ] && echo "$f"; done < /tmp/files.txt').stdout.strip()
            return ("fail", "arquivos que sobraram:\n" + left) if left else ("ok", r.output)
        steps.run("remoção", remove)

    return result
