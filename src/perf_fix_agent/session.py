""".perf/<id>/session.json: samples, environment, commit and verdict."""

from __future__ import annotations

import json
import os
import platform
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Session:
    id: str
    root: str
    worktree: str
    commit: str
    created: str
    bench: list[str]
    baseline_ns: list[int] = field(default_factory=list)
    candidate_ns: list[int] = field(default_factory=list)
    baseline_rss: list[int] = field(default_factory=list)
    candidate_rss: list[int] = field(default_factory=list)
    verdict: str = "prepared"
    ratio: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    check_ok: bool | None = None
    output_match: bool | None = None
    note: str = ""
    applied: bool = False
    seed: int = 0
    min_gain: float = 0.03
    env: dict[str, Any] = field(default_factory=dict)


def environment() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpus": os.cpu_count(),
    }


def dir_of(root: Path, sid: str) -> Path:
    return root / ".perf" / sid


def save(s: Session) -> None:
    d = dir_of(Path(s.root), s.id)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "session.json.tmp"
    tmp.write_text(json.dumps(asdict(s), indent=2), encoding="utf-8")
    os.replace(tmp, d / "session.json")


def load(root: Path, sid: str) -> Session:
    return Session(**json.loads((dir_of(root, sid) / "session.json").read_text(encoding="utf-8")))


def latest(root: Path) -> str | None:
    d = root / ".perf"
    ids = sorted(p.name for p in d.iterdir() if (p / "session.json").exists()) if d.exists() else []
    return ids[-1] if ids else None
