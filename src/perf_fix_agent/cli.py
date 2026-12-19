"""perf-fix: profile | prepare | verify | apply | undo | report"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from . import __version__, compare, profile_node, profile_py, report, session, stats, worktree
from .config import Config, ConfigError
from .config import load as load_config
from .runner import run

EXIT_OK, EXIT_NO, EXIT_USAGE, EXIT_TOOL = 0, 1, 2, 3


def say(msg: str) -> None:
    print(msg, flush=True)


def setup(args: argparse.Namespace) -> tuple[Path, Config]:
    root = worktree.repo_root(Path(args.dir).resolve())
    return root, load_config(root / "perf.toml")


def cmd_profile(args: argparse.Namespace) -> int:
    root, cfg = setup(args)
    n = args.top or cfg.top
    tmp = Path(tempfile.mkdtemp(prefix="perf-fix-"))
    try:
        if profile_py.is_python(cfg.bench):
            out = tmp / "run.prof"
            r = run(profile_py.wrap(cfg.bench, out), root, cfg.timeout_s)
            hot = profile_py.top(out, n, root) if out.exists() else []
        elif profile_node.is_node(cfg.bench):
            r = run(profile_node.wrap(cfg.bench, tmp), root, cfg.timeout_s)
            hot = profile_node.top(tmp, n)
        else:
            runs = [run(cfg.bench, root, cfg.timeout_s) for _ in range(3)]
            r = runs[0]
            walls = sorted(x.wall_ns for x in runs)
            hot = []
            say(
                f"whole-program timing only (no profiler for {cfg.bench[0]}): median {walls[1] / 1e6:.1f} ms over 3 runs, peak memory {(r.peak_rss_bytes or 0) / 1e6:.1f} MB"
            )
        if r.exit_code != 0:
            print(f"error: the bench command failed (exit {r.exit_code}):\n{r.stderr[-800:]}", file=sys.stderr)
            return EXIT_NO
        if args.json:
            say(
                json.dumps(
                    {
                        "wall_ms": round(r.wall_ns / 1e6, 1),
                        "peak_rss_bytes": r.peak_rss_bytes,
                        "hot": [h.__dict__ for h in hot],
                    },
                    indent=2,
                )
            )
        else:
            say(f"bench: {r.wall_ns / 1e6:.1f} ms, peak memory {(r.peak_rss_bytes or 0) / 1e6:.1f} MB")
            for h in hot:
                say(
                    f"{h.self_s * 1000:9.1f} ms self  {h.cumulative_s * 1000:9.1f} ms total  {h.calls:>8} calls  {h.function}"
                    + (f"\n{'':>44}called by {', '.join(h.callers)}" if h.callers else "")
                )
        return EXIT_OK
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cmd_prepare(args: argparse.Namespace) -> int:
    root, cfg = setup(args)
    if not args.allow_dirty and (d := worktree.dirty(root)):
        print(
            "error: uncommitted changes would make the baseline differ from the copy:\n"
            + "\n".join(f"  {x}" for x in d[:8])
            + "\nCommit or stash them, or pass --allow-dirty (the copy then includes them).",
            file=sys.stderr,
        )
        return EXIT_USAGE
    sid = datetime.now().strftime("%Y%m%d-%H%M%S")
    wt = worktree.add(root, sid, args.allow_dirty)
    commit = worktree.git(root, "rev-parse", "HEAD").stdout.decode().strip()
    session.save(
        session.Session(
            sid,
            str(root),
            str(wt),
            commit,
            datetime.now().isoformat(timespec="seconds"),
            cfg.bench,
            seed=cfg.seed,
            min_gain=cfg.min_gain,
            env=session.environment(),
        )
    )
    if args.json:
        say(json.dumps({"session": sid, "worktree": str(wt)}))
    else:
        say(f"session {sid}\nedit the copy here: {wt}\nthen run: perf-fix verify")
    return EXIT_OK


def pick(args: argparse.Namespace, root: Path) -> session.Session:
    sid = args.session or session.latest(root)
    if not sid:
        raise ConfigError("no session yet: run `perf-fix prepare`")
    return session.load(root, sid)


def cmd_verify(args: argparse.Namespace) -> int:
    root, cfg = setup(args)
    s = pick(args, root)
    wt = Path(s.worktree)
    patch = worktree.diff(wt)
    if not patch.strip():
        s.verdict, s.note = "no-change", "the copy has no changes yet"
        session.save(s)
        say(report.text(s))
        return EXIT_NO
    (session.dir_of(root, s.id)).mkdir(parents=True, exist_ok=True)
    (session.dir_of(root, s.id) / "change.patch").write_bytes(patch)
    s.baseline_ns, s.candidate_ns, s.baseline_rss, s.candidate_rss = [], [], [], []
    s.ratio = s.ci_low = s.ci_high = None
    s.note = ""
    chk = compare.run_check(cfg.check, wt, cfg.timeout_s)
    s.check_ok = None if chk is None else chk.exit_code == 0
    base = run(cfg.bench, root, cfg.timeout_s)
    cand = run(cfg.bench, wt, cfg.timeout_s)
    if base.exit_code != 0 or cand.exit_code != 0:
        s.verdict, s.note = (
            "bench-failed",
            f"baseline exit {base.exit_code}, candidate exit {cand.exit_code}: {(cand.stderr or base.stderr)[-300:]}",
        )
    else:
        s.output_match = compare.same_output(base.stdout, cand.stdout) if cfg.compare_stdout else None
        if s.check_ok is False:
            s.verdict, s.note = (
                "check-failed",
                f"the check failed in the copy:\n{((chk.stdout + chk.stderr) if chk else '')[-400:]}",
            )
        elif s.output_match is False:
            s.verdict, s.note = (
                "output-mismatch",
                f"output differs: {compare.first_difference(base.stdout, cand.stdout)}",
            )
        else:
            samples: dict[str, list[tuple[int, int]]] = {"B": [], "C": []}

            def measure(which: str) -> float:
                r = run(cfg.bench, root if which == "B" else wt, cfg.timeout_s)
                samples[which].append((r.wall_ns, r.peak_rss_bytes or 0))
                return float(r.wall_ns)

            for w in ("B", "C"):
                run(cfg.bench, root if w == "B" else wt, cfg.timeout_s)  # warm-up, not counted
            runs = args.runs or cfg.runs
            b, c, d = stats.run_adaptive(measure, runs, max(cfg.max_runs, runs), cfg.min_gain, cfg.seed)
            s.baseline_ns, s.candidate_ns = [int(x) for x in b], [int(x) for x in c]
            s.baseline_rss, s.candidate_rss = [x[1] for x in samples["B"] if x[1]], [x[1] for x in samples["C"] if x[1]]
            s.verdict, s.ratio, s.ci_low, s.ci_high = d.verdict, d.ratio, d.ci_low, d.ci_high
            s.note = (
                ""
                if d.verdict == "improved"
                else (
                    "the interval still includes 'no real gain'; this blocks apply"
                    if d.verdict == "inconclusive"
                    else "the candidate is slower"
                )
            )
    session.save(s)
    say(report.as_json(s) if args.json else report.text(s))
    return EXIT_OK if s.verdict == "improved" else EXIT_NO


def cmd_apply(args: argparse.Namespace) -> int:
    root, _ = setup(args)
    s = pick(args, root)
    if s.applied:
        say("already applied")
        return EXIT_OK
    why = None
    if s.verdict != "improved":
        why = f"the verdict is {s.verdict!r}; only a proven improvement is applied"
    elif s.check_ok is False:
        why = "the correctness check failed"
    elif s.output_match is False:
        why = "the output differs from the baseline"
    if why:
        print(f"refused: {why}", file=sys.stderr)
        return EXIT_NO
    patch = session.dir_of(root, s.id) / "change.patch"
    worktree.apply_patch(root, patch)
    s.applied = True
    session.save(s)
    say(f"applied {patch.name} to {root}. Review with `git diff`, then commit it yourself.")
    return EXIT_OK


def cmd_undo(args: argparse.Namespace) -> int:
    root, _ = setup(args)
    s = pick(args, root)
    if s.applied:
        worktree.apply_patch(root, session.dir_of(root, s.id) / "change.patch", reverse=True)
        s.applied = False
        say("reverted the applied change")
    if args.discard:
        worktree.remove(root, Path(s.worktree))
        say("removed the copy")
    session.save(s)
    return EXIT_OK


def cmd_report(args: argparse.Namespace) -> int:
    root, _ = setup(args)
    s = pick(args, root)
    say(report.markdown(s) if args.md else report.as_json(s) if args.json else report.text(s))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="perf-fix", description="The agent edits; this tool proves the speed-up.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(s: argparse.ArgumentParser, session_arg: bool = True) -> None:
        s.add_argument("--dir", default=".")
        s.add_argument("--json", action="store_true")
        if session_arg:
            s.add_argument("--session")

    pr = sub.add_parser("profile", help="top functions by self time for the bench command")
    common(pr, False)
    pr.add_argument("--top", type=int)
    pr.set_defaults(fn=cmd_profile)
    pp = sub.add_parser("prepare", help="create a private copy (git worktree) for the agent to edit")
    common(pp, False)
    pp.add_argument("--allow-dirty", action="store_true")
    pp.set_defaults(fn=cmd_prepare)
    v = sub.add_parser("verify", help="check, compare output, interleaved timing, verdict")
    common(v)
    v.add_argument("--runs", type=int)
    v.set_defaults(fn=cmd_verify)
    a = sub.add_parser("apply", help="apply a proven improvement to the real folder")
    common(a)
    a.set_defaults(fn=cmd_apply)
    u = sub.add_parser("undo", help="revert an applied change and optionally drop the copy")
    common(u)
    u.add_argument("--discard", action="store_true")
    u.set_defaults(fn=cmd_undo)
    r = sub.add_parser("report", help="text, JSON or a PR-ready Markdown table")
    common(r)
    r.add_argument("--md", action="store_true")
    r.set_defaults(fn=cmd_report)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args))
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE
    except worktree.GitError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_TOOL


if __name__ == "__main__":
    raise SystemExit(main())
