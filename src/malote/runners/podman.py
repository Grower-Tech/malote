from __future__ import annotations

import shlex
from concurrent.futures import ThreadPoolExecutor
from importlib import resources
from pathlib import Path

from .. import podman
from ..manifest import Manifest
from ..targets.registry import Target
from .base import Log, Runner, Shot, Step, StepRecorder, TargetResult, retry_network
from .capture import FONT_FAMILIES, fc_match_command, filter_ldd, locale_slug, parse_fc_match, sessions, shot_file


def _check(r: podman.Result) -> tuple[str, str]:
    return ("ok" if r.ok else "fail"), r.output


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

    def run(self, target: Target, pkg: Path, m: Manifest, launch_cmd: str, shots: Path) -> TargetResult:
        result = TargetResult(target.name, pkg.name, platform=target.platform)
        steps = StepRecorder(result)
        fam = target.family
        name, exe = m.app.name, m.app.exe
        after_install = ["binário", "ldd", "desktop", "smoke", "tela", "remoção"]

        with podman.Container(self.images[target.name], f"malote-test-{target.name}") as c:
            remote_pkg = f"/tmp/{pkg.name}"
            c.copy_in(pkg, remote_pkg)

            def install() -> tuple[bool, str]:
                r = c.exec(fam.install.format(pkg=remote_pkg), timeout=900)
                return r.ok, r.output
            if not steps.run("instalação", lambda: retry_network(install)):
                steps.skip(*after_install, reason="instalação não concluída")
                return result

            c.exec(f"{fam.list_files.format(name=name)} | while read -r f; do [ -f \"$f\" ] && echo \"$f\"; done > /tmp/files.txt")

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
                # que fonte cada família vira nesta distro: explica divergência visual entre alvos
                result.fonts = parse_fc_match(c.exec(fc_match_command(FONT_FAMILIES + m.test.fonts)).stdout)
                runs = sessions(m.test.screens)
                for i, s in enumerate(runs):
                    c.exec(f"printf %s {shlex.quote(s.script)} > /tmp/plan-{i}.sh")
                status, logs = "ok", []
                for loc in m.test.locales:
                    out = f"/tmp/shots/{locale_slug(loc)}"
                    for i, s in enumerate(runs):
                        r = c.exec(
                            f"sh /tmp/capture.sh {m.test.screenshot_size} {m.test.startup_wait} {out} "
                            f"{shlex.quote(loc)} /tmp/plan-{i}.sh {shlex.quote(s.command(launch_cmd))}",
                            timeout=m.test.startup_wait + s.seconds + 120,
                        )
                        got = []
                        for name in s.screens:
                            dest = shots / shot_file(target.name, loc, name)
                            if c.copy_out(f"{out}/{name}.png", dest):
                                result.screens.append(Shot(loc, name, dest.name))
                                got.append(name)
                        if not r.ok or len(got) < len(s.screens):
                            status = "fail"
                        args = f" {s.args}" if s.args else ""
                        logs.append(f"[{loc}{args}] telas: {', '.join(got) or 'nenhuma'} (código {r.returncode})\n{r.output}")
                if result.screens:
                    result.screenshot = result.screens[0].file
                return status, "\n\n".join(logs)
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
