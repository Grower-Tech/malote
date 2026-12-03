from __future__ import annotations

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import adapters, manifest, podman
from .deps import elf, resolver, runtime
from .packaging import desktop, nfpm, prebuilt
from .report import html
from .runners import RUNNERS, PodmanRunner, RunContext, Runner, Step, TargetResult
from .runners.capture import font_differences
from .targets.registry import TARGETS, Target
from .vision.compare import compare

Log = Callable[[str], None]
PLATFORMS = ("linux", "windows", "macos")
SUPPORTED = {"linux"}


@dataclass
class Project:
    root: Path
    m: manifest.Manifest
    adapter: adapters.Adapter | None
    log: Log
    verbose: bool = False

    @classmethod
    def open(cls, root: Path, log: Log = print, verbose: bool = False) -> "Project":
        root = root.resolve()
        m = manifest.load(root)
        adapter = adapters.resolve(root, m.app.adapter) if m.linux.input == "source" else None
        return cls(root, m, adapter, log, verbose)

    @property
    def adapter_name(self) -> str:
        return self.adapter.name if self.adapter else "prebuilt"

    @property
    def work(self) -> Path:
        return self.root / ".malote"

    @property
    def stage(self) -> Path:
        return self.work / "stage"

    @property
    def dist(self) -> Path:
        return self.root / "dist"

    @property
    def report_dir(self) -> Path:
        return self.root / "report"

    def targets(self, override: list[str] | None = None) -> tuple[list[Target], dict[str, str]]:
        m = self.m
        platform_of = {n: plat for plat in PLATFORMS for n in m.targets.for_platform(plat)}
        names = override or [n for plat in m.app.platforms for n in m.targets.for_platform(plat)]
        chosen, skipped = [], {}
        for name in names:
            t = TARGETS.get(name)
            plat = t.platform if t else platform_of.get(name)
            if plat is None:
                raise ValueError(f"alvo desconhecido: {name} (disponíveis: {', '.join(TARGETS)})")
            if plat not in m.app.platforms:
                skipped[name] = f"plataforma {plat} não está em app.platforms"
            elif plat not in SUPPORTED or t is None:
                skipped[name] = f"suporte a {plat} ainda não implementado"
            elif t.format not in m.formats.enabled:
                skipped[name] = f"formato {t.format} não está em formats.enabled"
            elif t.libc != "glibc":
                skipped[name] = f"precisa de build {t.libc}, ainda não suportado"
            else:
                chosen.append(t)
        return chosen, skipped


COPY_SRC = (
    "tar -C /src --exclude=./.malote --exclude=./dist --exclude=./report --exclude=./.git "
    "--exclude=./target --exclude=./build -cf - . | tar -C /build -xf -"
)


def _build_in_container(p: Project) -> None:
    a, m = p.adapter, p.m
    p.log(f"[build] adapter {a.name}")
    image = m.build.image or podman.ensure_image(f"builder-{a.builder}", a.containerfile(), verbose=p.verbose)
    body = "\n".join(m.build.command) if m.build.command else a.build_script(m)
    script = "\n".join(["set -eu", "mkdir -p /build", COPY_SRC, "cd /build", *m.build.pre, body])
    volumes: podman.Volumes = {p.root: "/src:ro", p.stage: "/out", **a.caches}
    r = podman.run_oneshot(image, script, volumes=volumes, env={"DESTDIR": "/out", **m.build.env}, stream=p.verbose)
    if not r.ok:
        raise podman.PodmanError(f"build falhou ({r.returncode})\n{r.output}")


def build(p: Project) -> Path:
    if p.stage.exists():
        shutil.rmtree(p.stage)
    p.stage.mkdir(parents=True)

    if p.m.linux.input == "prebuilt":
        layout = prebuilt.stage(p.root, p.m.linux.prebuilt, p.stage, p.m)
        p.log(f"[build] prebuilt {p.m.linux.prebuilt} ({layout})")
    else:
        _build_in_container(p)

    desktop.finalize(p.root, p.stage, p.m)
    files = sum(1 for f in p.stage.rglob("*") if f.is_file())
    if files == 0:
        raise podman.PodmanError("build terminou mas não instalou nada em $DESTDIR")
    p.log(f"[build] {files} arquivos em {p.stage.relative_to(p.root).as_posix()}")
    return p.stage


@dataclass
class Matrix:
    ready: list[Target]
    failed: dict[str, Step]  # alvo -> passo "imagem" que falhou (fail ou infra)
    runners: dict[str, Runner] = field(default_factory=dict)

    def podman_images(self) -> dict[str, str]:
        r = self.runners.get("podman")
        return r.images if isinstance(r, PodmanRunner) else {}


def prepare(p: Project, targets: list[Target]) -> Matrix:
    runners: dict[str, Runner] = {}
    failed: dict[str, Step] = {}
    for name in dict.fromkeys(t.runner for t in targets):
        runners[name] = RUNNERS[name]()
        group = [t for t in targets if t.runner == name]
        failed |= runners[name].prepare(group, p.m.targets.parallel, p.log, p.verbose)
    return Matrix([t for t in targets if t.name not in failed], failed, runners)


def package(p: Project, matrix: Matrix) -> dict[str, Path]:
    targets = matrix.ready
    if not p.stage.exists():
        raise FileNotFoundError("nada compilado ainda; rode `malote build` antes")
    scan = elf.scan(p.stage)
    p.log(f"[deps] {len(scan.external)} bibliotecas externas: {', '.join(sorted(scan.external)) or '-'}")
    libs = runtime.detect(p.stage)
    for lib in libs:
        p.log(f"[deps] {lib.runtime} carrega {lib.glob} em runtime: {lib.why}")
    res = resolver.resolve(p.m, scan.external, targets, matrix.podman_images(), runtime=libs)
    (p.work / "deps.json").write_text(json.dumps({
        "depends": res.depends,
        "unresolved": res.unresolved,
        "runtime": [lib.key for lib in libs],
    }, indent=2), encoding="utf-8", newline="\n")
    for t, sos in res.unresolved.items():
        p.log(f"[deps] aviso: {t} sem pacote para {', '.join(sos)}")

    pkgs = {}
    for fmt in sorted({t.format for t in targets}):
        pkgs[fmt] = nfpm.package(p.m, p.stage, p.work / "nfpm", p.dist, fmt, res.depends)
        p.log(f"[pacote] {pkgs[fmt].relative_to(p.root).as_posix()}")
    return pkgs


def _compare_screens(p: Project, results: list[TargetResult], shots: Path) -> dict[str, str]:
    references = {}
    for plat in dict.fromkeys(r.platform for r in results):
        ref_name = p.m.targets.reference_for(plat)
        if ref_name is None:
            continue
        references[plat] = ref_name
        ref = next((r for r in results if r.target == ref_name and r.screens), None)
        if ref is None:
            continue
        ref_shots = {s.key: s for s in ref.screens}
        for r in results:
            if r.platform != plat or r is ref:
                continue
            fonts = font_differences(r.fonts, ref.fonts)
            for shot in r.screens:
                base = ref_shots.get(shot.key)
                if base is None:
                    continue
                cmp = compare(shots / base.file, shots / shot.file, p.m.test.mask, p.m.test.ssim_threshold,
                              diff_out=shots / shot.file.replace(".png", ".diff.png"))
                if not cmp.passed and fonts:
                    cmp.note = "; ".join(filter(None, [cmp.note, "fontes diferentes da referência: " + "; ".join(fonts)]))
                shot.visual = cmp.to_dict() | {"locale": shot.locale, "screen": shot.screen, "display": shot.display}
                p.log(f"[visual] {r.target} {shot.display}/{shot.locale}/{shot.screen} vs {ref_name}: "
                      f"SSIM {cmp.ssim} {'ok' if cmp.passed else 'DIVERGENTE'}{' (' + cmp.note + ')' if cmp.note else ''}")
            compared = [s.visual for s in r.screens if s.visual]
            if compared:
                # a coluna "visual" e o código de saída olham a pior comparação
                r.visual = min(compared, key=lambda v: (v["passed"], v["ssim"]))
    return references


def test(p: Project, matrix: Matrix, skipped: dict[str, str]) -> Path:
    shots = p.report_dir / "shots"
    if p.report_dir.exists():
        shutil.rmtree(p.report_dir)
    shots.mkdir(parents=True)
    ctx = RunContext(
        launch_cmd=desktop.launch_command(p.stage, p.m),
        shots=shots,
        project=p.root,
        dotnet=any(p.stage.rglob("libcoreclr.so")),
    )

    def one(t: Target) -> TargetResult:
        pkg = p.dist / nfpm.FILENAMES[t.format].format(n=p.m.app.name, v=p.m.app.version)
        if not pkg.exists():
            return TargetResult(t.name, None, [Step("pacote", "fail", f"{pkg.name} não encontrado em dist/")], platform=t.platform)
        p.log(f"[teste] {t.name}: iniciando")
        r = matrix.runners[t.runner].run(t, pkg, p.m, ctx)
        p.log(f"[teste] {t.name}: {'ok' if r.ok else 'erro de rede (infra)' if r.infra else 'FALHOU'}")
        return r

    with ThreadPoolExecutor(max_workers=p.m.targets.parallel) as ex:
        results = list(ex.map(one, matrix.ready))
    results += [
        TargetResult(name, None, [step], platform=TARGETS[name].platform)
        for name, step in matrix.failed.items()
    ]
    references = _compare_screens(p, results, shots)

    deps = json.loads((p.work / "deps.json").read_text(encoding="utf-8")) if (p.work / "deps.json").exists() else {}
    out = html.write(p.report_dir, {
        "app": p.m.app.model_dump(),
        "adapter": p.adapter_name,
        "references": references,
        "results": [r.to_dict() for r in results],
        "packages": sorted(f.name for f in p.dist.glob("*") if f.is_file()) if p.dist.exists() else [],
        "skipped": skipped,
        "depends": deps.get("depends", {}),
        "unresolved": deps.get("unresolved", {}),
        "runtime": deps.get("runtime", []),
    })
    p.log(f"[relatório] {out}")
    return out


def all_ok(report: Path) -> bool:
    data = json.loads((report.parent / "results.json").read_text(encoding="utf-8"))
    return all(r["ok"] and (r["visual"] is None or r["visual"]["passed"]) for r in data["results"])
