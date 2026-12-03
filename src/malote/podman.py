from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

LABEL = "malote=1"


class PodmanError(RuntimeError):
    pass


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def output(self) -> str:
        return (self.stdout + self.stderr).strip()


def available() -> bool:
    return shutil.which("podman") is not None


def _run(args: list[str], check: bool = False, timeout: float | None = None, stream: bool = False) -> Result:
    if not available():
        raise PodmanError("podman não encontrado no PATH")
    try:
        if stream:
            p = subprocess.run(["podman", *args], timeout=timeout)
            r = Result(p.returncode, "", "")
        else:
            p = subprocess.run(["podman", *args], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout)
            r = Result(p.returncode, p.stdout, p.stderr)
    except subprocess.TimeoutExpired:
        r = Result(124, "", f"timeout após {timeout}s")
    if check and not r.ok:
        raise PodmanError(f"podman {' '.join(args)} falhou ({r.returncode}):\n{r.output}")
    return r


def image_exists(tag: str) -> bool:
    return _run(["image", "exists", tag]).ok


def ensure_image(name: str, containerfile_text: str, verbose: bool = False) -> str:
    # a tag carrega o hash do Containerfile: editar o arquivo força rebuild
    digest = hashlib.sha256(containerfile_text.encode()).hexdigest()[:12]
    tag = f"localhost/malote-{name}:{digest}"
    if image_exists(tag):
        return tag
    with tempfile.TemporaryDirectory() as d:
        cf = Path(d) / "Containerfile"
        cf.write_text(containerfile_text, encoding="utf-8", newline="\n")
        _run(["build", "-t", tag, "-f", str(cf), "--label", LABEL, d], check=True, stream=verbose)
    return tag


Volumes = dict[Path | str, str]


def _volume_args(volumes: Volumes | None) -> list[str]:
    args = []
    for host, ctr in (volumes or {}).items():
        # str sem "/" = volume nomeado do podman (cache de cargo, go, etc.)
        src = str(host.resolve()) if isinstance(host, Path) else host
        args += ["-v", f"{src}:{ctr}"]
    return args


def run_oneshot(
    image: str,
    command: str | list[str],
    volumes: Volumes | None = None,
    env: dict[str, str] | None = None,
    workdir: str | None = None,
    timeout: float | None = None,
    stream: bool = False,
) -> Result:
    args = ["run", "--rm", "--label", LABEL, "--security-opt", "label=disable", *_volume_args(volumes)]
    for k, v in (env or {}).items():
        args += ["-e", f"{k}={v}"]
    if workdir:
        args += ["-w", workdir]
    if isinstance(command, str):
        args += ["--entrypoint", "sh", image, "-c", command]
    else:
        args += [image, *command]
    return _run(args, timeout=timeout, stream=stream)


class Container:
    def __init__(self, image: str, name_prefix: str = "malote"):
        self.image = image
        self.name = f"{name_prefix}-{uuid.uuid4().hex[:8]}"
        self.started = False

    def __enter__(self) -> "Container":
        _run(
            # SYS_PTRACE: eu-stack/gdb tiram a pilha do app quando ele congela
            ["run", "-d", "--name", self.name, "--label", LABEL, "--security-opt", "label=disable",
             "--cap-add", "SYS_PTRACE", "--entrypoint", "sleep", self.image, "infinity"],
            check=True,
        )
        self.started = True
        return self

    def __exit__(self, *exc) -> None:
        if self.started:
            _run(["rm", "-f", "-t", "0", self.name])

    def exec(self, command: str, timeout: float | None = 600, env: dict[str, str] | None = None) -> Result:
        args = ["exec"]
        for k, v in (env or {}).items():
            args += ["-e", f"{k}={v}"]
        return _run([*args, self.name, "sh", "-c", command], timeout=timeout)

    def copy_in(self, src: Path, dest: str) -> None:
        _run(["cp", str(src), f"{self.name}:{dest}"], check=True)

    def copy_out(self, src: str, dest: Path) -> bool:
        return _run(["cp", f"{self.name}:{src}", str(dest)]).ok


class Sidecar:
    """Contêiner auxiliar (fixture) iniciado com `podman run -d <args>`; sai com logs e é removido."""

    def __init__(self, run_args: list[str]):
        self.run_args = run_args
        self.id = ""

    def start(self) -> Result:
        r = _run(self.run_args, timeout=600)
        if r.ok:
            self.id = r.stdout.strip().splitlines()[-1]
        return r

    def running(self) -> bool:
        return bool(self.id) and _run(["inspect", "-f", "{{.State.Running}}", self.id]).stdout.strip() == "true"

    def logs(self) -> str:
        return _run(["logs", self.id]).output if self.id else ""

    def stop(self) -> None:
        if self.id:
            _run(["rm", "-f", "-t", "2", self.id])


def cleanup() -> int:
    r = _run(["ps", "-aq", "--filter", f"label={LABEL}"])
    ids = r.stdout.split()
    if ids:
        _run(["rm", "-f", *ids])
    return len(ids)
