from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

import typer

from . import adapters, manifest, pipeline, podman
from .targets.registry import TARGETS

app = typer.Typer(help="Compila, empacota e testa apps Linux em várias distros com podman.", no_args_is_help=True)

PathArg = Annotated[Path, typer.Argument(help="diretório do projeto")]
TargetsOpt = Annotated[Optional[str], typer.Option("--targets", "-t", help="lista separada por vírgula")]
VerboseOpt = Annotated[bool, typer.Option("--verbose", "-v", help="mostra a saída dos builds")]


def _open(path: Path, verbose: bool) -> pipeline.Project:
    if not podman.available():
        typer.secho("podman não encontrado no PATH", fg="red", err=True)
        raise typer.Exit(2)
    try:
        return pipeline.Project.open(path, log=typer.echo, verbose=verbose)
    except (FileNotFoundError, ValueError) as e:
        typer.secho(str(e), fg="red", err=True)
        raise typer.Exit(2)


def _targets(p: pipeline.Project, targets: str | None):
    chosen, skipped = p.targets(targets.split(",") if targets else None)
    for t, why in skipped.items():
        typer.secho(f"[alvos] pulando {t}: {why}", fg="yellow")
    if not chosen:
        typer.secho("nenhum alvo para testar", fg="red", err=True)
        raise typer.Exit(2)
    return chosen, skipped


def _guard(fn):
    try:
        return fn()
    except podman.PodmanError as e:
        typer.secho(str(e), fg="red", err=True)
        raise typer.Exit(1)


@app.command()
def init(path: PathArg = Path(".")):
    """Cria um malote.toml com o adapter detectado."""
    target = path / manifest.MANIFEST_NAME
    if target.exists():
        typer.secho(f"{target} já existe", fg="yellow")
        raise typer.Exit(1)
    found = adapters.detect(path)
    adapter = found[0][0].name if found else "auto"
    name = path.resolve().name.lower().replace("_", "-")
    target.write_text(manifest.TEMPLATE.format(name=name, adapter=adapter, gui="true"))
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
        typer.echo(f"{t.name:14} {t.format:10} {t.libc:6} {t.base}")


@app.command()
def build(path: PathArg = Path("."), verbose: VerboseOpt = False):
    """Compila o projeto no contêiner do adapter."""
    p = _open(path, verbose)
    _guard(lambda: pipeline.build(p))


@app.command()
def package(path: PathArg = Path("."), targets: TargetsOpt = None, verbose: VerboseOpt = False):
    """Resolve dependências e gera os pacotes."""
    p = _open(path, verbose)
    chosen, _ = _targets(p, targets)
    _guard(lambda: pipeline.package(p, chosen, pipeline.target_images(p, chosen)))


@app.command()
def test(path: PathArg = Path("."), targets: TargetsOpt = None, verbose: VerboseOpt = False):
    """Instala e testa os pacotes já gerados em cada alvo."""
    p = _open(path, verbose)
    chosen, skipped = _targets(p, targets)
    report = _guard(lambda: pipeline.test(p, chosen, pipeline.target_images(p, chosen), skipped))
    raise typer.Exit(0 if pipeline.all_ok(report) else 1)


@app.command()
def run(path: PathArg = Path("."), targets: TargetsOpt = None, verbose: VerboseOpt = False):
    """build + package + test."""
    p = _open(path, verbose)
    chosen, skipped = _targets(p, targets)

    def go():
        pipeline.build(p)
        images = pipeline.target_images(p, chosen)
        pipeline.package(p, chosen, images)
        return pipeline.test(p, chosen, images, skipped)

    report = _guard(go)
    raise typer.Exit(0 if pipeline.all_ok(report) else 1)


@app.command()
def clean():
    """Remove contêineres que sobraram de execuções interrompidas."""
    typer.echo(f"{podman.cleanup()} contêineres removidos")


if __name__ == "__main__":
    app()
