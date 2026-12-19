"""node --cpu-prof writes a .cpuprofile (JSON); self time per function comes from its samples and time deltas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .profile_py import Hot


def is_node(argv: list[str]) -> bool:
    return Path(argv[0]).name.lower() in ("node", "node.exe")


def wrap(argv: list[str], out_dir: Path) -> list[str]:
    return [argv[0], "--cpu-prof", f"--cpu-prof-dir={out_dir}", *argv[1:]]


def parse(profile: dict[str, Any], n: int) -> list[Hot]:
    nodes = {nd["id"]: nd for nd in profile["nodes"]}
    parent: dict[int, int] = {}
    for nd in profile["nodes"]:
        for c in nd.get("children", []):
            parent[c] = nd["id"]
    self_us: dict[int, float] = {}
    for sid, dt in zip(profile.get("samples", []), profile.get("timeDeltas", []), strict=False):
        self_us[sid] = self_us.get(sid, 0.0) + dt

    def label(nid: int) -> str:
        cf = nodes[nid]["callFrame"]
        name = cf.get("functionName") or "(anonymous)"
        url = cf.get("url") or ""
        return f"{Path(url).name or '(native)'}:{cf.get('lineNumber', 0) + 1}({name})"

    agg: dict[str, Hot] = {}
    callers: dict[str, dict[str, float]] = {}
    for nid, us in self_us.items():
        lab = label(nid)
        h = agg.setdefault(lab, Hot(lab, 0.0, 0.0, 0))
        h.self_s += us / 1e6
        h.calls += 1
        if nid in parent:
            c = callers.setdefault(lab, {})
            c[label(parent[nid])] = c.get(label(parent[nid]), 0.0) + us
    for lab, h in agg.items():
        h.self_s = round(h.self_s, 6)
        h.cumulative_s = h.self_s
        h.callers = [k for k, _ in sorted(callers.get(lab, {}).items(), key=lambda kv: -kv[1])[:3]]
    return sorted(agg.values(), key=lambda h: -h.self_s)[:n]


def top(out_dir: Path, n: int) -> list[Hot]:
    files = sorted(out_dir.glob("*.cpuprofile"))
    if not files:
        raise FileNotFoundError(
            "node wrote no .cpuprofile; did the script exit through process.exit before the profile was flushed?"
        )
    return parse(json.loads(files[-1].read_text(encoding="utf-8")), n)
