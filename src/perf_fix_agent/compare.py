"""Output equality after normalising what is not a behaviour change, and the correctness check."""

from __future__ import annotations

from pathlib import Path

from .runner import Run, run


def normalise(text: str) -> str:
    """Line endings and trailing spaces do not count as a difference."""
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").rstrip().split("\n"))


def same_output(a: str, b: str) -> bool:
    return normalise(a) == normalise(b)


def first_difference(a: str, b: str) -> str:
    la, lb = normalise(a).split("\n"), normalise(b).split("\n")
    for i, (x, y) in enumerate(zip(la, lb, strict=False), 1):
        if x != y:
            return f"line {i}: baseline {x[:80]!r} vs candidate {y[:80]!r}"
    return f"one output is longer: {len(la)} vs {len(lb)} lines"


def run_check(argv: list[str], cwd: Path, timeout_s: float) -> Run | None:
    """The correctness check, run in the candidate copy. None when no check is configured."""
    return run(argv, cwd, timeout_s) if argv else None
