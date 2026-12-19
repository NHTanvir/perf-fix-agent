"""Interleaved A/B schedule, median ratio, seeded bootstrap interval, decision and auto-extend. Pure functions."""

from __future__ import annotations

import random
import statistics
from collections.abc import Callable
from dataclasses import dataclass


def schedule(pairs: int) -> list[str]:
    """B C, C B, B C, ...: baseline (B) and candidate (C) alternate order so drift and cache warmth hit both."""
    out: list[str] = []
    for i in range(pairs):
        out += ["B", "C"] if i % 2 == 0 else ["C", "B"]
    return out


def median_ratio(base: list[float], cand: list[float]) -> float:
    return statistics.median(cand) / statistics.median(base)


def bootstrap_ci(
    base: list[float], cand: list[float], seed: int, iters: int = 2000, level: float = 0.95
) -> tuple[float, float]:
    """Percentile interval of the ratio of medians (candidate / baseline). The seed makes it repeatable."""
    rng = random.Random(seed)
    ratios = []
    for _ in range(iters):
        b = statistics.median(rng.choices(base, k=len(base)))
        c = statistics.median(rng.choices(cand, k=len(cand)))
        ratios.append(c / b)
    ratios.sort()
    lo = ratios[int(((1 - level) / 2) * iters)]
    hi = ratios[min(iters - 1, int((1 - (1 - level) / 2) * iters))]
    return lo, hi


@dataclass
class Decision:
    verdict: str  # improved | regressed | inconclusive
    ratio: float
    ci_low: float
    ci_high: float
    n: int

    @property
    def gain(self) -> float:
        return 1 - self.ratio


def decide(base: list[float], cand: list[float], min_gain: float, seed: int) -> Decision:
    ratio = median_ratio(base, cand)
    lo, hi = bootstrap_ci(base, cand, seed)
    if hi < 1 - min_gain:
        verdict = "improved"
    elif lo > 1:
        verdict = "regressed"
    else:
        verdict = "inconclusive"
    return Decision(verdict, ratio, lo, hi, min(len(base), len(cand)))


def run_adaptive(
    measure: Callable[[str], float], runs: int, max_runs: int, min_gain: float, seed: int
) -> tuple[list[float], list[float], Decision]:
    """Measure `runs` pairs; while the answer is inconclusive, add more pairs up to `max_runs`."""
    base: list[float] = []
    cand: list[float] = []
    todo = runs
    while True:
        for which in schedule(todo):
            (base if which == "B" else cand).append(measure(which))
        d = decide(base, cand, min_gain, seed)
        if d.verdict != "inconclusive" or len(base) >= max_runs:
            return base, cand, d
        todo = min(max(5, runs // 2), max_runs - len(base))
