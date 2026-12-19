"""cProfile around the bench command, then the top functions by self time with their callers."""

from __future__ import annotations

import pstats
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Hot:
    function: str
    self_s: float
    cumulative_s: float
    calls: int
    callers: list[str] = field(default_factory=list)


def is_python(argv: list[str]) -> bool:
    n = Path(argv[0]).name.lower()
    return n.startswith("python") or n in ("py", "py.exe") or argv[0] == sys.executable


def wrap(argv: list[str], out: Path) -> list[str]:
    """`python script.py args` becomes `python -m cProfile -o out script.py args`."""
    return [argv[0], "-m", "cProfile", "-o", str(out), *argv[1:]]


def top(stats_file: Path, n: int, root: Path | None = None) -> list[Hot]:
    st = pstats.Stats(str(stats_file))
    rows = []
    for (path, line, name), (_cc, nc, tt, ct, callers) in st.stats.items():  # type: ignore[attr-defined]
        if path.startswith("<") and name.startswith("<") and path != "~":
            continue
        if root is not None and path not in ("~",) and not str(path).startswith(str(root)):
            continue
        who = [
            f"{Path(cp).name}:{cl}({cn}) x{v[0]}"
            for (cp, cl, cn), v in sorted(callers.items(), key=lambda kv: -kv[1][2])[:3]
        ]
        label = f"{Path(path).name}:{line}({name})" if path != "~" else name
        rows.append(Hot(label, round(tt, 6), round(ct, 6), nc, who))
    rows.sort(key=lambda h: -h.self_s)
    return rows[:n]
