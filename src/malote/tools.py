"""Ferramentas baixadas sob demanda e guardadas em ~/.cache/malote/tools."""
from __future__ import annotations

import threading
import urllib.request
from pathlib import Path

CACHE = Path.home() / ".cache/malote/tools"
DOTNET_STACK_URL = "https://aka.ms/dotnet-stack/linux-x64"  # executável avulso, dispensa o SDK
_lock = threading.Lock()


def dotnet_stack(log=print) -> Path | None:
    """Caminho local do dotnet-stack para Linux x64; None se não deu para baixar (cai no eu-stack)."""
    dest = CACHE / "dotnet-stack-linux-x64"
    with _lock:  # vários alvos em paralelo pedem a mesma ferramenta
        if dest.is_file() and dest.stat().st_size > 0:
            return dest
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        try:
            with urllib.request.urlopen(DOTNET_STACK_URL, timeout=120) as r, tmp.open("wb") as f:
                while chunk := r.read(1 << 16):
                    f.write(chunk)
            tmp.replace(dest)
        except OSError as e:
            tmp.unlink(missing_ok=True)
            log(f"[ferramentas] dotnet-stack não baixado ({e}); a pilha de congelamento usa eu-stack")
            return None
        dest.chmod(0o755)
        return dest
