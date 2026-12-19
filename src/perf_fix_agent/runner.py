"""Spawn argv without a shell: wall time from perf_counter_ns, peak memory from the OS."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class Run:
    exit_code: int | None
    timed_out: bool
    wall_ns: int
    peak_rss_bytes: int | None
    stdout: str
    stderr: str


def _win_peak(handle: int) -> int | None:
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    c = Counters()
    c.cb = ctypes.sizeof(c)
    ok = ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(handle), ctypes.byref(c), c.cb)  # type: ignore[attr-defined]
    return int(c.PeakWorkingSetSize) if ok else None


def kill_tree(proc: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run(argv: list[str], cwd: Path, timeout_s: float, env: dict[str, str] | None = None) -> Run:
    kwargs: dict[str, Any] = (
        {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    out: list[bytes] = []
    err: list[bytes] = []
    start = time.perf_counter_ns()
    try:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env={**os.environ, **(env or {})},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            **kwargs,
        )
    except OSError as error:
        return Run(127, False, 0, None, "", f"cannot start {argv[0]}: {error}")
    threads = [
        threading.Thread(target=lambda s=s, sink=sink: sink.append(s.read()) or None, daemon=True)
        for s, sink in ((proc.stdout, out), (proc.stderr, err))
    ]
    for t in threads:
        t.start()
    timed_out = False
    peak: int | None = None
    deadline = time.monotonic() + timeout_s
    if sys.platform == "win32":
        handle = int(getattr(proc, "_handle", 0))
        while proc.poll() is None:
            if time.monotonic() > deadline:
                timed_out = True
                kill_tree(proc)
                break
            p = _win_peak(handle) if handle else None
            peak = max(peak or 0, p or 0) or peak
            time.sleep(0.005)
        proc.wait()
        code: int | None = proc.returncode
    else:
        timer = threading.Timer(timeout_s, kill_tree, args=(proc,))
        timer.start()
        _, status, usage = os.wait4(proc.pid, 0)
        timer.cancel()
        proc.returncode = os.waitstatus_to_exitcode(status)
        code = proc.returncode
        timed_out = code == -signal.SIGKILL and (time.monotonic() >= deadline - 0.05)
        peak = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    wall = time.perf_counter_ns() - start
    for t in threads:
        t.join(timeout=5)
    return Run(
        None if timed_out else code,
        timed_out,
        wall,
        peak,
        b"".join(out).decode("utf-8", "replace"),
        b"".join(err).decode("utf-8", "replace"),
    )
