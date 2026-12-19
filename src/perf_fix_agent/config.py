"""perf.toml, read as data. Unknown keys and wrong types are errors."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class ConfigError(Exception):
    pass


@dataclass
class Config:
    bench: list[str]
    check: list[str] = field(default_factory=list)
    compare_stdout: bool = True
    runs: int = 10
    max_runs: int = 40
    min_gain: float = 0.03
    timeout_s: int = 300
    seed: int = 0
    top: int = 15


def parse(data: dict[str, Any], where: str = "perf.toml") -> Config:
    known = {"bench", "check", "compare_stdout", "runs", "max_runs", "min_gain", "timeout_s", "seed", "top"}
    for k in data:
        if k not in known:
            raise ConfigError(f"{where}: unknown key '{k}' (known: {', '.join(sorted(known))})")
    for key in ("bench", "check"):
        v = data.get(key, [] if key == "check" else None)
        if not isinstance(v, list) or (key == "bench" and not v) or not all(isinstance(x, str) for x in v):
            raise ConfigError(
                f'{where}: \'{key}\' must be an argv list of strings, for example ["python", "scripts/report.py"] (never a shell string)'
            )
    cfg = Config(list(data["bench"]), list(data.get("check", [])))
    for key in ("runs", "max_runs", "timeout_s", "top"):
        if key in data:
            if isinstance(data[key], bool) or not isinstance(data[key], int) or data[key] < 1:
                raise ConfigError(f"{where}: '{key}' must be a positive integer")
            setattr(cfg, key, data[key])
    if "seed" in data:
        if isinstance(data["seed"], bool) or not isinstance(data["seed"], int):
            raise ConfigError(f"{where}: 'seed' must be an integer")
        cfg.seed = data["seed"]
    if "min_gain" in data:
        g = data["min_gain"]
        if isinstance(g, bool) or not isinstance(g, (int, float)) or not 0 <= g < 1:
            raise ConfigError(f"{where}: 'min_gain' must be a number from 0 to below 1")
        cfg.min_gain = float(g)
    if "compare_stdout" in data:
        if not isinstance(data["compare_stdout"], bool):
            raise ConfigError(f"{where}: 'compare_stdout' must be true or false")
        cfg.compare_stdout = data["compare_stdout"]
    if cfg.max_runs < cfg.runs:
        raise ConfigError(f"{where}: 'max_runs' must be at least 'runs'")
    return cfg


def load(path: Path) -> Config:
    if not path.exists():
        raise ConfigError(f"{path} not found. Create it with a `bench` argv list; see the README")
    try:
        return parse(tomllib.loads(path.read_text(encoding="utf-8")), str(path))
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from error
