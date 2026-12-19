"""A private git worktree for the agent to edit; the baseline stays in the real folder. Patches move changes between them."""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(Exception):
    pass


def git(cwd: Path, *args: str, check: bool = True, input_: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, input=input_, check=False)
    except FileNotFoundError as error:
        raise GitError("git is not installed or not on PATH") from error
    if check and r.returncode != 0:
        raise GitError(f"git {' '.join(args[:2])} failed: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r


def repo_root(cwd: Path) -> Path:
    return Path(git(cwd, "rev-parse", "--show-toplevel").stdout.decode().strip())


def dirty(root: Path) -> list[str]:
    out = git(root, "status", "--porcelain").stdout.decode("utf-8", "replace")
    return [ln for ln in out.splitlines() if ".perf/" not in ln and ln[3:].strip() not in ("perf.toml", ".perf")]


def exclude_perf(root: Path) -> None:
    path = Path(git(root, "rev-parse", "--git-path", "info/exclude").stdout.decode().strip())
    path = path if path.is_absolute() else root / path
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if ".perf/" not in text.splitlines():
        path.write_text(text + ("\n" if text and not text.endswith("\n") else "") + ".perf/\n", encoding="utf-8")


def add(root: Path, sid: str, allow_dirty: bool) -> Path:
    exclude_perf(root)
    wt = root / ".perf" / f"wt-{sid}"
    git(root, "worktree", "add", "--detach", str(wt), "HEAD")
    if allow_dirty:
        patch = git(root, "diff", "HEAD", "--binary").stdout
        if patch:
            git(wt, "apply", "--whitespace=nowarn", "-", input_=patch)
        for name in (
            git(root, "ls-files", "--others", "--exclude-standard", "-z").stdout.decode("utf-8", "replace").split("\0")
        ):
            if name and not name.startswith(".perf/") and name != "perf.toml":
                (wt / name).parent.mkdir(parents=True, exist_ok=True)
                (wt / name).write_bytes((root / name).read_bytes())
    return wt


def diff(wt: Path) -> bytes:
    """Everything the agent changed in the copy, new files included."""
    git(wt, "add", "-N", ".")
    return git(wt, "diff", "--binary", "HEAD").stdout


def apply_patch(root: Path, patch: Path, reverse: bool = False) -> None:
    flags = ["-R"] if reverse else []
    git(root, "apply", "--check", *flags, str(patch))
    git(root, "apply", "--whitespace=nowarn", *flags, str(patch))


def remove(root: Path, wt: Path) -> None:
    git(root, "worktree", "remove", "--force", str(wt), check=False)
