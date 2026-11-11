from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from elftools.common.exceptions import ELFError
from elftools.elf.dynamic import DynamicSection
from elftools.elf.elffile import ELFFile


@dataclass
class ElfScan:
    needed: set[str] = field(default_factory=set)
    provided: set[str] = field(default_factory=set)

    @property
    def external(self) -> set[str]:
        return self.needed - self.provided


def is_elf(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def scan(stage: Path) -> ElfScan:
    result = ElfScan()
    for path in stage.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        if ".so" in path.name:
            result.provided.add(path.name)
        if not is_elf(path):
            continue
        try:
            with path.open("rb") as f:
                for section in ELFFile(f).iter_sections():
                    if not isinstance(section, DynamicSection):
                        continue
                    for tag in section.iter_tags():
                        if tag.entry.d_tag == "DT_NEEDED":
                            result.needed.add(tag.needed)
                        elif tag.entry.d_tag == "DT_SONAME":
                            result.provided.add(tag.soname)
        except ELFError:
            continue
    # symlinks tipo libfoo.so.1 -> libfoo.so.1.2.3 também contam como fornecidos
    result.provided |= {p.name for p in stage.rglob("*.so*") if p.is_symlink()}
    return result
