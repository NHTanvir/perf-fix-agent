---
name: perf-fix
description: "Speed up slow Python or Node code and prove the gain: profile, edit a private copy, verify with interleaved timing, then apply. Use when asked to optimise, speed up or reduce the memory of a command."
---

# perf-fix

`perf.toml` in the repo root names the `bench` command (argv list), an optional `check` command and the thresholds. Never edit the real folder directly.

1. `perf-fix profile` : read the hot functions (self time, callers). Pick the biggest one you can safely improve.
2. `perf-fix prepare` : prints the path of a private copy. Make every edit there, and only there.
3. Edit the copy. Keep behaviour identical: the bench output is compared byte for byte (line endings and trailing spaces aside) and the `check` command must pass.
4. `perf-fix verify` : interleaved baseline/candidate runs and a bootstrap interval. Read the verdict.
   - `improved`: go on to apply.
   - `inconclusive`: the gain is not proven. Make a bigger change or stop; do not apply.
   - `output-mismatch` or `check-failed`: your change altered behaviour. Fix it or revert.
5. `perf-fix apply` : refuses anything that is not `improved`. Then show `git diff` to the user and let them commit.
6. `perf-fix report --md` : a table with raw samples to paste into a PR. `perf-fix undo` reverts an applied change.

Do not weaken tests, change the bench command or add caches that only help this input.
