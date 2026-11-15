from __future__ import annotations

import shlex
from concurrent.futures import ThreadPoolExecutor
from importlib import resources
from pathlib import Path

from .. import podman
from ..manifest import Manifest
from ..targets.registry import Target
from .base import Log, Runner, StepRecorder, TargetResult


def _check(r: podman.Result) -> tuple[str, str]:
    return ("ok" if r.ok else "fail"), r.output


class PodmanRunner(Runner):
    name = "podman"

    def __init__(self) -> None:
        self.images: dict[str, str] = {}

    def prepare(self, targets: list[Target], parallel: int, log: Log, verbose: bool) -> dict[str, str]:
        log(f"[imagens] preparando {', '.join(t.name for t in targets)}")

        def one(t: Target) -> str | Exception:
            try:
                return podman.ensure_image(f"target-{t.name}", t.containerfile(), verbose=verbose)
            except podman.PodmanError as e:
                return e

        failed = {}
        with ThreadPoolExecutor(max_workers=parallel) as ex:
            for t, tag in zip(targets, ex.map(one, targets)):
                if isinstance(tag, Exception):
                    failed[t.name] = str(tag)[-4000:]
                    log(f"[imagens] {t.name}: FALHOU, alvo será marcado como falha")
                else:
                    self.images[t.name] = tag
        return failed

    def run(self, target: Target, pkg: Path, m: Manifest, launch_cmd: str, shots: Path) -> TargetResult:
        result = TargetResult(target.name, pkg.name, platform=target.platform)
        steps = StepRecorder(result)
        fam = target.family
        name, exe = m.app.name, m.app.exe
        after_install = ["binário", "ldd", "desktop", "smoke", "tela", "remoção"]

        with podman.Container(self.images[target.name], f"malote-test-{target.name}") as c:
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
                files = c.exec("grep '\\.desktop$' /tmp/files.txt").stdout.split()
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
                with resources.as_file(resources.files("malote.runners.scripts") / "capture.sh") as script:
                    c.copy_in(script, "/tmp/capture.sh")
                r = c.exec(
                    f"sh /tmp/capture.sh {m.test.screenshot_size} {m.test.startup_wait} /tmp/shot.png {shlex.quote(launch_cmd)}",
                    timeout=m.test.startup_wait + 120,
                )
                if not r.ok:
                    return "fail", r.output
                dest = shots / f"{target.name}.png"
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
