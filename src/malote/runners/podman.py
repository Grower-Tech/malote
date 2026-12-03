from __future__ import annotations

import shlex
import time
from concurrent.futures import ThreadPoolExecutor
from importlib import resources
from pathlib import Path

from .. import podman, tools
from ..manifest import Manifest
from ..targets.registry import Target
from .base import Freeze, Log, Runner, RunContext, Shot, Step, StepRecorder, TargetResult, retry_network
from .capture import (
    FONT_FAMILIES, capture_command, container_fixture_args, fc_match_command, filter_ldd, local_fixture_command,
    locale_slug, parse_fc_match, parse_freeze, parse_print, serial_command, sessions, shot_file,
)

# script do pacote -> caminho no contêiner de teste
SCRIPTS = {
    "capture.sh": "/tmp/capture.sh",
    "capture-wayland.sh": "/tmp/capture-wayland.sh",
    "print.sh": "/tmp/print.sh",
    "common.sh": "/tmp/malote-common.sh",
    "ping.py": "/tmp/malote-ping.py",
    "stack.sh": "/tmp/malote-stack.sh",
}


def _check(r: podman.Result) -> tuple[str, str]:
    return ("ok" if r.ok else "fail"), r.output


def _copy_scripts(c: podman.Container) -> None:
    for name, dest in SCRIPTS.items():
        with resources.as_file(resources.files("malote.runners.scripts") / name) as script:
            c.copy_in(script, dest)


class _Fixtures:
    """Fixtures e porta serial de um alvo: sobem antes do smoke e descem antes da remoção."""

    def __init__(self, c: podman.Container, m: Manifest, ctx: RunContext):
        self.c, self.m, self.ctx = c, m, ctx
        self.sidecars: list[tuple[str, podman.Sidecar]] = []
        self.local: list[tuple[str, str]] = []  # (nome, pid)

    @property
    def wanted(self) -> bool:
        return bool(self.m.test.fixtures or self.m.test.serial)

    def _alive(self, name: str) -> bool:
        for n, sc in self.sidecars:
            if n == name:
                return sc.running()
        pid = dict(self.local).get(name, "")
        return bool(pid) and self.c.exec(f"kill -0 {shlex.quote(pid)}").ok

    def _log_of(self, name: str) -> str:
        for n, sc in self.sidecars:
            if n == name:
                return sc.logs()
        return self.c.exec(f"cat /tmp/malote-fixture-{name}.log 2>/dev/null").output

    def start(self) -> tuple[str, str]:
        c, serial, logs = self.c, self.m.test.serial, []
        if serial:
            c.exec(serial_command(serial))
            logs.append(f"porta serial: {serial.device} <-> tcp 127.0.0.1:{serial.port} (a fixture conecta na porta)")
        for fx in self.m.test.fixtures:
            if fx.image:
                sc = podman.Sidecar(container_fixture_args(fx, serial, c.name, self.ctx.project, podman.LABEL))
                r = sc.start()
                if not r.ok:
                    return "fail", "\n".join([*logs, f"fixture {fx.name}: podman run falhou\n{r.output}"])
                self.sidecars.append((fx.name, sc))
                where = f"contêiner {fx.image}"
            else:
                r = c.exec(local_fixture_command(fx, serial))
                pid = r.stdout.strip().splitlines()[-1] if r.ok and r.stdout.strip() else ""
                self.local.append((fx.name, pid))
                where = f"processo pid {pid or '?'}"
            time.sleep(fx.wait)
            if not self._alive(fx.name):
                return "fail", "\n".join([*logs, f"fixture {fx.name} encerrou logo ao subir:", self._log_of(fx.name)])
            if fx.ready:
                deadline = time.monotonic() + 30
                while not c.exec(f"sh -c {shlex.quote(fx.ready)}", timeout=15).ok:
                    if time.monotonic() > deadline:
                        return "fail", "\n".join([*logs, f"fixture {fx.name}: `{fx.ready}` não passou em 30s",
                                                  self._log_of(fx.name)])
                    time.sleep(0.5)
            logs.append(f"fixture {fx.name}: de pé ({where})")
        if serial:
            check = f"[ -e {shlex.quote(serial.device)} ]"
            for _ in range(20):
                if c.exec(check).ok:
                    break
                time.sleep(0.5)
            else:
                return "fail", "\n".join([*logs, f"nenhuma fixture conectou em tcp 127.0.0.1:{serial.port}: "
                                                 f"{serial.device} não foi criado",
                                          c.exec("cat /tmp/malote-serial.log").output])
            logs.append(f"{serial.device} pronto")
        return "ok", "\n".join(logs)

    def stop(self) -> str:
        out = []
        for name, _ in [*self.sidecars, *self.local]:
            text = self._log_of(name).strip()
            out.append(f"--- fixture {name}\n{text or '(sem saída)'}")
        for _, sc in self.sidecars:
            sc.stop()
        for _, pid in self.local:
            if pid:
                self.c.exec(f"kill {shlex.quote(pid)} 2>/dev/null")
        if self.m.test.serial:
            self.c.exec("pkill -f 'socat -d -d tcp-listen' 2>/dev/null")
        return "\n".join(out)


class PodmanRunner(Runner):
    name = "podman"

    def __init__(self) -> None:
        self.images: dict[str, str] = {}

    def prepare(self, targets: list[Target], parallel: int, log: Log, verbose: bool) -> dict[str, Step]:
        log(f"[imagens] preparando {', '.join(t.name for t in targets)}")

        def one(t: Target) -> tuple[str, str]:
            tag = ""

            def attempt() -> tuple[bool, str]:
                nonlocal tag
                try:
                    tag = podman.ensure_image(f"target-{t.name}", t.containerfile(), verbose=verbose)
                    return True, tag
                except podman.PodmanError as e:
                    return False, str(e)[-4000:]

            status, out = retry_network(attempt)
            return status, (tag if status == "ok" else out)

        failed: dict[str, Step] = {}
        with ThreadPoolExecutor(max_workers=parallel) as ex:
            for t, (status, out) in zip(targets, ex.map(one, targets)):
                if status == "ok":
                    self.images[t.name] = out
                    continue
                failed[t.name] = Step("imagem", status, out)
                why = "erro de rede (infra)" if status == "infra" else "FALHOU"
                log(f"[imagens] {t.name}: {why}, alvo não será testado")
        return failed

    def run(self, target: Target, pkg: Path, m: Manifest, ctx: RunContext) -> TargetResult:
        result = TargetResult(target.name, pkg.name, platform=target.platform)
        steps = StepRecorder(result)
        fam = target.family
        name, exe = m.app.name, m.app.exe
        shots = ctx.shots
        t = m.test

        with podman.Container(self.images[target.name], f"malote-test-{target.name}") as c:
            fixtures = _Fixtures(c, m, ctx)
            after_install = ["binário", "ldd", "desktop", *(["fixtures"] if fixtures.wanted else []), "smoke",
                             *(["impressão"] if t.print else []), "tela", "remoção"]
            remote_pkg = f"/tmp/{pkg.name}"
            c.copy_in(pkg, remote_pkg)

            def install() -> tuple[bool, str]:
                r = c.exec(fam.install.format(pkg=remote_pkg), timeout=900)
                return r.ok, r.output
            if not steps.run("instalação", lambda: retry_network(install)):
                steps.skip(*after_install, reason="instalação não concluída")
                return result

            c.exec(f"{fam.list_files.format(name=name)} | while read -r f; do [ -f \"$f\" ] && echo \"$f\"; done > /tmp/files.txt")
            _copy_scripts(c)

            steps.run("binário", lambda: _check(c.exec(f"command -v {shlex.quote(exe)}")))

            def ldd():
                r = c.exec('while read -r f; do ldd "$f" 2>/dev/null | grep "not found" | sed "s|^|$f: |"; done < /tmp/files.txt')
                missing, ignored = filter_ldd(r.stdout, m.deps.ignored(target.format))
                note = ("\n\nopcionais (deps.optional / deps.overrides." + target.format + ".ignore):\n"
                        + "\n".join(ignored)) if ignored else ""
                if missing:
                    return "fail", "\n".join(missing) + note
                return "ok", "nenhuma biblioteca faltando" + note
            steps.run("ldd", ldd)

            def desktop():
                files = c.exec("grep '\\.desktop$' /tmp/files.txt").stdout.split()
                if not files:
                    return ("fail", "app gui sem .desktop") if m.app.gui else ("skip", "sem .desktop")
                return _check(c.exec("desktop-file-validate " + " ".join(map(shlex.quote, files))))
            steps.run("desktop", desktop)

            try:
                if fixtures.wanted:
                    steps.run("fixtures", fixtures.start)
                self._smoke(c, m, steps)
                if t.print:
                    steps.run("impressão", lambda: self._print(c, m, target, shots, result))
                if m.app.gui:
                    steps.run("tela", lambda: self._screens(c, m, target, ctx, result))
                else:
                    steps.skip("tela", reason="app.gui = false")
            finally:
                if fixtures.wanted:
                    logs = fixtures.stop()
                    step = next((s for s in result.steps if s.name == "fixtures"), None)
                    if step is not None and logs:
                        step.log = (step.log + "\n\n" + logs).strip()

            def remove():
                r = c.exec(fam.remove.format(name=name), timeout=600)
                if not r.ok:
                    return "fail", r.output
                left = c.exec('while read -r f; do [ -e "$f" ] && echo "$f"; done < /tmp/files.txt').stdout.strip()
                return ("fail", "arquivos que sobraram:\n" + left) if left else ("ok", r.output)
            steps.run("remoção", remove)

        return result

    @staticmethod
    def _smoke(c: podman.Container, m: Manifest, steps: StepRecorder) -> None:
        if not m.test.smoke:
            steps.skip("smoke", reason="nenhum comando em test.smoke")
            return

        def smoke():
            logs, status = [], "ok"
            for cmd in m.test.smoke:
                r = c.exec(f"timeout 60 sh -c {shlex.quote(cmd)}", timeout=90)
                logs.append(f"$ {cmd}  (código {r.returncode})\n{r.output}")
                status = status if r.ok else "fail"
            return status, "\n\n".join(logs)
        steps.run("smoke", smoke)

    @staticmethod
    def _print(c: podman.Container, m: Manifest, target: Target, shots: Path, result: TargetResult) -> tuple[str, str]:
        p, q = m.test.print, shlex.quote
        out = "/tmp/malote-print-out"
        r = c.exec(f"sh /tmp/print.sh {q(m.test.locales[0])} {p.timeout:g} {out} {q(p.command)}",
                   timeout=p.timeout + 180)
        info = parse_print(r.output)
        if info is None:
            return "fail", r.output
        pdf, page = shots / f"{target.name}--print.pdf", shots / f"{target.name}--print.png"
        c.copy_out(f"{out}/print.pdf", pdf)
        has_page = c.copy_out(f"{out}/page.png", page)
        result.print = {"pdf": pdf.name, "page": page.name if has_page else None, **info}
        return ("ok" if r.ok else "fail"), r.output

    @staticmethod
    def _screens(c: podman.Container, m: Manifest, target: Target, ctx: RunContext,
                 result: TargetResult) -> tuple[str, str]:
        t = m.test
        # que fonte cada família vira nesta distro: explica divergência visual entre alvos
        result.fonts = parse_fc_match(c.exec(fc_match_command(FONT_FAMILIES + t.fonts)).stdout)
        env = {"MALOTE_FREEZE_TIMEOUT": f"{t.freeze_timeout:g}", "MALOTE_IBUS": "1" if t.ibus else "0"}
        if ctx.dotnet and t.freeze_timeout:
            tool = tools.dotnet_stack()
            if tool:
                c.copy_in(tool, "/tmp/malote-dotnet-stack")
                c.exec("chmod 755 /tmp/malote-dotnet-stack")

        status, logs = "ok", []
        for display in t.displays:
            screens = t.screens_for(display)
            left_out = [s.name for s in t.screens if s not in screens]
            if left_out:
                logs.append(f"[{display}] fora desta captura (cliques/teclas usam xdotool, só X11): {', '.join(left_out)}")
            runs = sessions(screens)
            for i, s in enumerate(runs):
                c.exec(f"printf %s {shlex.quote(s.script)} > /tmp/plan-{display}-{i}.sh")
            for loc in t.locales:
                out = f"/tmp/shots/{display}/{locale_slug(loc)}"
                for i, s in enumerate(runs):
                    r = c.exec(
                        capture_command(display, t.screenshot_size, t.startup_wait, out, loc,
                                        f"/tmp/plan-{display}-{i}.sh", s.command(ctx.launch_cmd)),
                        timeout=t.startup_wait + s.seconds + 60 + 2 * t.freeze_timeout * (len(s.screens) + 1) + 180,
                        env=env,
                    )
                    got = []
                    for name in s.screens:
                        dest = ctx.shots / shot_file(target.name, loc, name, display)
                        if c.copy_out(f"{out}/{name}.png", dest):
                            result.screens.append(Shot(loc, name, dest.name, display=display))
                            got.append(name)
                    frozen = parse_freeze(r.output)
                    if frozen:
                        result.freezes.append(Freeze(display, loc, *frozen))
                    if frozen or not r.ok or len(got) < len(s.screens):
                        status = "fail"
                    head = f"[{display} {loc}{' ' + s.args if s.args else ''}] telas: {', '.join(got) or 'nenhuma'}"
                    if frozen:
                        head += f" · CONGELOU na tela {frozen[0]}"
                    logs.append(f"{head} (código {r.returncode})\n{r.output}")
        if result.screens:
            result.screenshot = result.screens[0].file
        return status, "\n\n".join(logs)
