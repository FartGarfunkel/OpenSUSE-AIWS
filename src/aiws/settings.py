"""Layered settings: shipped defaults < /etc/aiws < ~/.config/aiws.

Only the user layer is ever written by AIWS tools; the system layer is for
distro/OEM overrides. Values are addressed with dotted keys, e.g.
``agents.default`` or ``updates.agents_on_zypper``.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from . import paths


def _read(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, PermissionError):
        return {}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def defaults() -> dict:
    return _read(paths.DEFAULT_SETTINGS)


def load() -> dict:
    return _merge(_merge(defaults(), _read(paths.SYSTEM_SETTINGS)), _read(paths.USER_SETTINGS))


def get(key: str, default: Any = None) -> Any:
    node: Any = load()
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _coerce(value: str) -> Any:
    """CLI values arrive as strings; accept JSON literals (true, 3, "x")."""
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return value


def set(key: str, value: Any, *, raw: bool = False) -> None:  # noqa: A001 - mirrors CLI verb
    if raw and isinstance(value, str):
        value = _coerce(value)
    user = _read(paths.USER_SETTINGS)
    node = user
    parts = key.split(".")
    for part in parts[:-1]:
        nxt = node.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            node[part] = nxt
        node = nxt
    node[parts[-1]] = value
    save_user(user)


def reset(key: str) -> None:
    user = _read(paths.USER_SETTINGS)
    node = user
    parts = key.split(".")
    for part in parts[:-1]:
        node = node.get(part)
        if not isinstance(node, dict):
            return
    node.pop(parts[-1], None)
    save_user(user)


def save_user(data: dict) -> None:
    paths.CONFIG.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=paths.CONFIG, prefix=".settings.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, paths.USER_SETTINGS)
