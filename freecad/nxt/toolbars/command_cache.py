"""Commands seen in earlier sessions, for the drawer and command search.

FreeCAD registers a workbench's commands only when the workbench first
loads in a session, so a fresh session lists few of them. Each command
read is kept here, with its workbench, label and icon (a PNG data URL:
an unloaded workbench's icon files are not on FreeCAD's search path), and
offered until it is live again. Running one loads its workbench first.

The cache is a JSON file in FreeCAD's user cache folder; a damaged or
foreign file is ignored, and rewritten at the next read. It records the
FreeCAD version it was made with (another version starts it afresh: its
commands may have changed) and which workbenches are indexed, every
command of theirs read; a workbench no longer installed takes its
commands with it.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import FreeCAD as App

FILE = "nxt-commands.json"
VERSION = 2


@dataclass(frozen=True)
class Cached:
    """A command as last seen: enough to list, draw and run it."""

    key: str
    text: str
    tip: str
    pixmap: str
    groups: frozenset[str]
    #: The workbench to load before running it; "" for none.
    workbench: str
    #: A PNG data URL, drawn when it was live.
    icon: str


def path() -> Path | None:
    """Where the cache lives: FreeCAD's cache folder, else its data folder.

    None outside FreeCAD (neither is known).
    """
    for name in ("getUserCachePath", "getUserAppDataDir"):
        finder = getattr(App, name, None)
        if callable(finder):
            return Path(finder()) / FILE
    return None


def _read() -> Any:
    where = path()
    if where is None:
        return None
    try:
        return json.loads(where.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load() -> dict[str, Cached]:
    """The cached commands by key; none if the file is missing or bad."""
    data = _read()
    if not isinstance(data, dict) or data.get("version") != VERSION:
        return {}
    found: dict[str, Cached] = {}
    for item in data.get("commands", []):
        with contextlib.suppress(KeyError, TypeError, AttributeError):
            cached = Cached(str(item["key"]), str(item["text"]),
                            str(item["tip"]), str(item["pixmap"]),
                            frozenset(str(g) for g in item["groups"]),
                            str(item["workbench"]), str(item["icon"]))
            found[cached.key] = cached
    return found


def freecad_version() -> str:
    """FreeCAD's version and build, as the cache records it."""
    try:
        return ".".join(str(part) for part in App.Version()[:4])
    except Exception:  # noqa: BLE001 - outside FreeCAD
        return ""


def made_with() -> str:
    """The FreeCAD version the cache was made with; "" if none."""
    data = _read()
    return str(data.get("freecad", "")) if isinstance(data, dict) else ""


def indexed() -> set[str]:
    """The workbenches whose every command the cache holds."""
    data = _read()
    value = data.get("indexed", []) if isinstance(data, dict) else []
    return {str(v) for v in value} if isinstance(value, list) else set()


def labels() -> dict[str, str]:
    """The cached workbenches' labels, by name."""
    data = _read()
    value = data.get("workbenches", {}) if isinstance(data, dict) else {}
    return {str(k): str(v) for k, v in value.items()} \
        if isinstance(value, dict) else {}


def save(commands: Iterable[Cached], workbenches: dict[str, str],
         done: Iterable[str] = ()) -> None:
    """Write the cache whole, replacing the file in one step.

    `done` are the indexed workbenches.
    """
    target = path()
    if target is None:
        return
    data: dict[str, Any] = {
        "version": VERSION,
        "freecad": freecad_version(),
        "indexed": sorted(set(done)),
        "workbenches": dict(sorted(workbenches.items())),
        "commands": [{"key": c.key, "text": c.text, "tip": c.tip,
                      "pixmap": c.pixmap, "groups": sorted(c.groups),
                      "workbench": c.workbench, "icon": c.icon}
                     for c in sorted(commands, key=lambda c: c.key)]}
    with contextlib.suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=target.parent,
                                             prefix=".nxt-commands")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        os.replace(temporary, target)


def workbench_of(groups: Iterable[str], known: Iterable[str]) -> str:
    """The workbench to load for a command shown in `groups`.

    "" when any loaded workbench shows it (a global command) or none of
    the `known` workbenches does.
    """
    names = sorted(set(groups) & set(known))
    return names[0] if names else ""
