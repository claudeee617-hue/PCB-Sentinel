"""Local manufacturer profile manager (Freebuff-owned, F16).

Custom profiles are stored as JSON under the data directory. Built-in profiles
from ``engine.profiles`` are never overwritten or deleted.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .engine.profiles import MANUFACTURER_PROFILES


def _path(data_dir: Path) -> Path:
    return Path(data_dir) / "manufacturer_profiles.json"


def load_custom(data_dir: Path) -> dict[str, dict]:
    p = _path(data_dir)
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def save_custom(data_dir: Path, profiles: dict[str, dict]) -> None:
    _path(data_dir).write_text(json.dumps(profiles, indent=2, sort_keys=True), encoding="utf-8")


def all_profiles(data_dir: Path) -> dict[str, dict]:
    out = dict(MANUFACTURER_PROFILES)
    out.update(load_custom(data_dir))
    return out


def upsert(data_dir: Path, name: str, profile: dict[str, Any]) -> dict[str, dict]:
    if not name or not isinstance(profile, dict):
        raise ValueError("profile name and object are required")
    custom = load_custom(data_dir)
    custom[name] = profile
    save_custom(data_dir, custom)
    return all_profiles(data_dir)


def delete(data_dir: Path, name: str) -> dict[str, dict]:
    if name in MANUFACTURER_PROFILES:
        raise ValueError("built-in profiles cannot be deleted")
    custom = load_custom(data_dir)
    custom.pop(name, None)
    save_custom(data_dir, custom)
    return all_profiles(data_dir)
