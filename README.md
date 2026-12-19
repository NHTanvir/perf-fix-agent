# perf-fix-agent: let an AI coding agent speed up slow code, and prove the gain

```
perf-fix profile            # top functions by self time, with callers (Python: cProfile, Node: --cpu-prof)
perf-fix prepare            # a private git worktree: the agent edits only this copy
perf-fix verify             # check + output comparison + interleaved A/B timing + bootstrap 95% CI
perf-fix apply              # refuses anything that is not a proven improvement;   perf-fix undo
perf-fix report --md        # PR-ready table with raw samples, commit and machine info
```

`perf.toml`:

```toml
bench = ["python", "scripts/report.py", "--rows", "200000"]   # argv, never a shell string
check = ["pytest", "-q", "tests/test_report.py"]
compare_stdout = true
runs = 10            # per side; extended up to max_runs while the answer is close
max_runs = 40
min_gain = 0.03      # the CI's upper bound must be below 1 - min_gain
```

- **The agent writes the change, the tool proves it.** No automatic rewrite rules; `SKILL.md` teaches the loop `profile -> prepare -> edit the copy -> verify -> apply`.
- **Honest statistics.** Baseline and candidate runs alternate (B C, C B, ...), one warm-up each, median ratio with a seeded bootstrap 95% interval; an inconclusive result is extended to `max_runs` and then blocks `apply`.
- **Behaviour must not change.** `apply` is also blocked by a failing `check`, or by a stdout difference after normalising line endings and trailing spaces.
- **Shell-free on every OS.** argv-only subprocesses; peak memory from `os.wait4` (Unix) or `GetProcessMemoryInfo` (Windows, polled while the process runs).
- **Stdlib only.** Python and Node get real profilers; any other language gets whole-program timing and memory.
- `apply` writes the change into your folder but never commits.

Exit codes: 0 ok, 1 not proven / refused, 2 usage or config, 3 git or tool problem.

## Limits

- Only checked with unit-level fakes so far; the timing loop and worktree flow have not been run on a real project here.
- The Windows memory reading is polled (5 ms), so a very short spike can be missed.
- Node's profile is flushed only when the process exits normally.

MIT licensed.
