"""Text, JSON and a PR-ready Markdown table."""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict

from .session import Session


def ms(ns: list[int]) -> list[float]:
    return [round(x / 1e6, 2) for x in ns]


def mb(b: list[int]) -> str:
    return f"{statistics.median(b) / 1e6:.1f} MB" if b else "n/a"


def text(s: Session) -> str:
    if not s.baseline_ns:
        return f"session {s.id}: {s.verdict} (no timing yet; run `perf-fix verify`)"
    b, c = statistics.median(s.baseline_ns) / 1e6, statistics.median(s.candidate_ns) / 1e6
    ci = f"[{s.ci_low:.3f}, {s.ci_high:.3f}]" if s.ci_low is not None and s.ci_high is not None else "n/a"
    return f"session {s.id}: {s.verdict.upper()}\nmedian {b:.1f} ms -> {c:.1f} ms (ratio {s.ratio:.3f}, 95% CI {ci}, {len(s.baseline_ns)} runs each)\npeak memory {mb(s.baseline_rss)} -> {mb(s.candidate_rss)}\ncheck: {s.check_ok}, output identical: {s.output_match}{chr(10) + s.note if s.note else ''}"


def markdown(s: Session) -> str:
    lines = [f"## perf-fix-agent: {s.verdict}", "", "| | baseline | candidate |", "|---|---|---|"]
    if s.baseline_ns:
        lines += [
            f"| median time | {statistics.median(s.baseline_ns) / 1e6:.1f} ms | {statistics.median(s.candidate_ns) / 1e6:.1f} ms |",
            f"| runs | {len(s.baseline_ns)} | {len(s.candidate_ns)} |",
            f"| peak memory (median) | {mb(s.baseline_rss)} | {mb(s.candidate_rss)} |",
        ]
        ci = f"{s.ci_low:.3f} to {s.ci_high:.3f}" if s.ci_low is not None and s.ci_high is not None else "n/a"
        lines += [
            "",
            f"Median ratio (candidate / baseline): **{s.ratio:.3f}**, 95% bootstrap CI {ci} (seed {s.seed}, interleaved runs, required gain {s.min_gain:.0%}).",
            f"Correctness check: {'passed' if s.check_ok else 'not run' if s.check_ok is None else 'FAILED'}. Output identical: {s.output_match}.",
        ]
        lines += [
            "",
            "<details><summary>Raw samples (ms)</summary>",
            "",
            f"baseline: {ms(s.baseline_ns)}",
            "",
            f"candidate: {ms(s.candidate_ns)}",
            "",
            "</details>",
        ]
    if s.note:
        lines += ["", f"Note: {s.note}"]
    lines += [
        "",
        f"Commit `{s.commit[:10]}` · {s.env.get('platform', '')} · Python {s.env.get('python', '')} · {s.env.get('cpus', '?')} CPUs",
        "",
    ]
    return "\n".join(lines)


def as_json(s: Session) -> str:
    return json.dumps(asdict(s), indent=2)
