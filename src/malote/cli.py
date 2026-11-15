from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

import typer

from . import adapters, manifest, pipeline, podman
from .report import merge as report_merge
from .targets.registry import TARGETS

app = typer.Typer(help="Compila, empacota e testa apps em várias distros com podman.", no_args_is_help=True)
report_app = typer.Typer(help="Relatórios.", no_args_is_help=True)
app.add_typer(report_app, name="report")

PathArg = Annotated[Path, typer.Argument(help="diretório do projeto")]
TargetsOpt = Annotated[Optional[str], typer.Option("--targets", "-t", help="lista separada por vírgula")]
VerboseOpt = Annotated[bool, typer.Option("--verbose", "-v", help="mostra a saída dos builds")]


def _fail(msg: str, code: int = 2):
    typer.secho(msg, fg="red", err=True)
    raise typer.Exit(code)


def _open(path: Path, verbose: bool) -> pipeline.Project:
    try:
        return pipeline.Project.open(path, log=typer.echo, verbose=verbose)
    except (FileNotFoundError, ValueError) as e:
        _fail(str(e))


def _targets(p: pipeline.Project, targets: str | None):
    try:
        chosen, skipped = p.targets(targets.split(",") if targets else None)
    except ValueError as e:
        _fail(str(e))
    for t, why in skipped.items():
        typer.secho(f"[alvos] pulando {t}: {why}", fg="yellow")
    if not chosen:
        _fail("nenhum alvo para testar")
    return chosen, skipped


def _guard(fn):
    try:
        return fn()
    except (podman.PodmanError, FileNotFoundError) as e:
        _fail(str(e), 1)


@app.command()
def init(path: PathArg = Path(".")):
    """Cria um malote.toml com o adapter detectado."""
    target = path / manifest.MANIFEST_NAME
    if target.exists():
        _fail(f"{target} já existe", 1)
    found = adapters.detect(path)
    adapter = found[0][0].name if found else "auto"
    name = path.resolve().name.lower().replace("_", "-")
    target.write_text(manifest.TEMPLATE.format(name=name, adapter=adapter, gui="true"), encoding="utf-8")
    typer.echo(f"criado {target} (adapter: {adapter})")


@app.command()
def detect(path: PathArg = Path(".")):
    """Mostra quais adapters reconhecem o projeto."""
    found = adapters.detect(path)
    if not found:
        typer.echo("nenhum adapter reconheceu o projeto")
    for a, score in found:
        typer.echo(f"{a.name:8} {score}")


@app.command()
def targets():
    """Lista os alvos disponíveis."""
    for t in TARGETS.values():
        typer.echo(f"{t.name:14} {t.platform:8} {t.format:10} {t.libc:6} {t.base}")


@app.command()
def build(path: PathArg = Path("."), verbose: VerboseOpt = False):
    """Compila o projeto (ou copia o build pronto) para o staging."""
    p = _open(path, verbose)
    _guard(lambda: pipeline.build(p))


@app.command()
def package(path: PathArg = Path("."), targets: TargetsOpt = None, verbose: VerboseOpt = False):
    """Resolve dependências e gera os pacotes."""
    p = _open(path, verbose)
    chosen, _ = _targets(p, targets)
    _guard(lambda: pipeline.package(p, pipeline.prepare(p, chosen)))


@app.command()
def test(path: PathArg = Path("."), targets: TargetsOpt = None, verbose: VerboseOpt = False):
    """Instala e testa os pacotes já gerados em cada alvo."""
    p = _open(path, verbose)
    chosen, skipped = _targets(p, targets)
    report = _guard(lambda: pipeline.test(p, pipeline.prepare(p, chosen), skipped))
    raise typer.Exit(0 if pipeline.all_ok(report) else 1)


@app.command()
def run(path: PathArg = Path("."), targets: TargetsOpt = None, verbose: VerboseOpt = False):
    """build + package + test."""
    p = _open(path, verbose)
    chosen, skipped = _targets(p, targets)

    def go():
        pipeline.build(p)
        matrix = pipeline.prepare(p, chosen)
        pipeline.package(p, matrix)
        return pipeline.test(p, matrix, skipped)

    report = _guard(go)
    raise typer.Exit(0 if pipeline.all_ok(report) else 1)


@app.command()
def clean():
    """Remove contêineres que sobraram de execuções interrompidas."""
    typer.echo(f"{_guard(podman.cleanup)} contêineres removidos")


@report_app.command("merge")
def merge(
    inputs: Annotated[list[Path], typer.Argument(help="arquivos results.json")],
    out: Annotated[Path, typer.Option("--out", "-o", help="pasta do relatório final")] = Path("report"),
):
    """Junta relatórios de vários jobs num só."""
    try:
        typer.echo(report_merge.merge(inputs, out))
    except (ValueError, FileNotFoundError) as e:
        _fail(str(e), 1)


if __name__ == "__main__":
    app()
