from __future__ import annotations

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import adapters, manifest, podman
from .deps import elf, resolver
from .packaging import desktop, nfpm
from .report import html
from .targets.registry import Target, get
from .testing.runner import Step, TargetResult, run_target
from .vision.compare import compare

Log = Callable[[str], None]


@dataclass
class Project:
    root: Path
    m: manifest.Manifest
    adapter: adapters.Adapter
    log: Log
    verbose: bool = False

    @classmethod
    def open(cls, root: Path, log: Log = print, verbose: bool = False) -> "Project":
        root = root.resolve()
        m = manifest.load(root)
        return cls(root, m, adapters.resolve(root, m.app.adapter), log, verbose)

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
        chosen, skipped = [], {}
        for name in override or self.m.targets.names:
            t = get(name)
            if t.format not in self.m.formats.enabled:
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


def build(p: Project) -> Path:
    a, m = p.adapter, p.m
    p.log(f"[build] adapter {a.name}")
    image = m.build.image or podman.ensure_image(f"builder-{a.builder}", a.containerfile(), verbose=p.verbose)
    if p.stage.exists():
        shutil.rmtree(p.stage)
    p.stage.mkdir(parents=True)

    body = "\n".join(m.build.command) if m.build.command else a.build_script(m)
    script = "\n".join(["set -eu", "mkdir -p /build", COPY_SRC, "cd /build", *m.build.pre, body])
    volumes: podman.Volumes = {p.root: "/src:ro", p.stage: "/out", **a.caches}
    r = podman.run_oneshot(image, script, volumes=volumes, env={"DESTDIR": "/out", **m.build.env}, stream=p.verbose)
    if not r.ok:
        raise podman.PodmanError(f"build falhou ({r.returncode})\n{r.output}")

    desktop.finalize(p.root, p.stage, m)
    files = sum(1 for f in p.stage.rglob("*") if f.is_file())
    if files == 0:
        raise podman.PodmanError("build terminou mas não instalou nada em $DESTDIR")
    p.log(f"[build] {files} arquivos em {p.stage.relative_to(p.root)}")
    return p.stage


@dataclass
class Images:
    ready: list[Target]
    tags: dict[str, str]
    failed: dict[str, str]  # alvo -> log do build da imagem


def target_images(p: Project, targets: list[Target]) -> Images:
    p.log(f"[imagens] preparando {', '.join(t.name for t in targets)}")

    def one(t: Target) -> str | Exception:
        try:
            return podman.ensure_image(f"target-{t.name}", t.containerfile(), verbose=p.verbose)
        except podman.PodmanError as e:
            return e

    with ThreadPoolExecutor(max_workers=p.m.targets.parallel) as ex:
        out = Images([], {}, {})
        for t, tag in zip(targets, ex.map(one, targets)):
            if isinstance(tag, Exception):
                out.failed[t.name] = str(tag)[-4000:]
                p.log(f"[imagens] {t.name}: FALHOU, alvo será marcado como falha")
            else:
                out.ready.append(t)
                out.tags[t.name] = tag
    return out


def package(p: Project, images: Images) -> dict[str, Path]:
    targets = images.ready
    if not p.stage.exists():
        raise FileNotFoundError("nada compilado ainda; rode `malote build` antes")
    scan = elf.scan(p.stage)
    p.log(f"[deps] {len(scan.external)} bibliotecas externas: {', '.join(sorted(scan.external)) or '-'}")
    res = resolver.resolve(p.m, scan.external, targets, images.tags)
    (p.work / "deps.json").write_text(json.dumps({"depends": res.depends, "unresolved": res.unresolved}, indent=2))
    for t, sos in res.unresolved.items():
        p.log(f"[deps] aviso: {t} sem pacote para {', '.join(sos)}")

    pkgs = {}
    for fmt in sorted({t.format for t in targets}):
        pkgs[fmt] = nfpm.package(p.m, p.stage, p.work / "nfpm", p.dist, fmt, res.depends)
        p.log(f"[pacote] {pkgs[fmt].relative_to(p.root)}")
    return pkgs


def test(p: Project, images: Images, skipped: dict[str, str]) -> Path:
    shots = p.report_dir / "shots"
    if p.report_dir.exists():
        shutil.rmtree(p.report_dir)
    shots.mkdir(parents=True)
    launch = desktop.launch_command(p.stage, p.m)

    def one(t: Target) -> TargetResult:
        pkg = p.dist / nfpm.FILENAMES[t.format].format(n=p.m.app.name, v=p.m.app.version)
        if not pkg.exists():
            return TargetResult(t.name, None)
        p.log(f"[teste] {t.name}: iniciando")
        r = run_target(t, images.tags[t.name], pkg, p.m, launch, shots)
        p.log(f"[teste] {t.name}: {'ok' if r.ok else 'FALHOU'}")
        return r

    with ThreadPoolExecutor(max_workers=p.m.targets.parallel) as ex:
        results = list(ex.map(one, images.ready))
    results += [TargetResult(name, None, [Step("imagem", "fail", log)]) for name, log in images.failed.items()]

    ref_name = p.m.targets.reference_target
    ref = next((r for r in results if r.target == ref_name and r.screenshot), None)
    for r in results:
        if not r.screenshot or ref is None or r is ref:
            continue
        cmp = compare(shots / ref.screenshot, shots / r.screenshot, p.m.test.mask, p.m.test.ssim_threshold,
                      diff_out=shots / f"{r.target}.diff.png")
        r.visual = cmp.to_dict()
        p.log(f"[visual] {r.target} vs {ref_name}: SSIM {cmp.ssim} {'ok' if cmp.passed else 'DIVERGENTE'}")

    deps = json.loads((p.work / "deps.json").read_text()) if (p.work / "deps.json").exists() else {}
    out = html.write(p.report_dir, {
        "app": p.m.app.model_dump(),
        "adapter": p.adapter.name,
        "reference": ref_name,
        "results": [r.to_dict() for r in results],
        "packages": sorted(f.name for f in p.dist.glob("*") if f.is_file()) if p.dist.exists() else [],
        "skipped": skipped,
        "depends": deps.get("depends", {}),
        "unresolved": deps.get("unresolved", {}),
    })
    p.log(f"[relatório] {out}")
    return out


def all_ok(report: Path) -> bool:
    data = json.loads((report.parent / "results.json").read_text())
    return all(r["ok"] and (r["visual"] is None or r["visual"]["passed"]) for r in data["results"])
