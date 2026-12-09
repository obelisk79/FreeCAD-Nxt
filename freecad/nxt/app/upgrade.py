"""Settings carried forward from the Nxt version last run.

LastVersion records the last Nxt version run with this FreeCAD profile;
0.7.32 began recording it, so "" means 0.7.31 or older (or a fresh
install). Each change of a default that earlier users should get once,
whatever they had set, is made here, keyed on that version.
"""

from __future__ import annotations

from ..core import settings
from .version import __version__

#: Up to this version the dynamic toolbars were experimental and off by
#: default: users coming from it get them switched on, once.
TOOLBARS_EXPERIMENTAL_UNTIL = (0, 7, 31)


def version_tuple(text: str) -> tuple[int, ...]:
    """"0.7.31" as (0, 7, 31); unreadable parts count as 0."""
    parts = []
    for part in text.strip().split("."):
        digits = "".join(c for c in part if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def run(current: str = __version__) -> None:
    """Carry settings forward from the last version run, then record it."""
    last = str(settings.get("LastVersion") or "")
    if not last or version_tuple(last) <= TOOLBARS_EXPERIMENTAL_UNTIL:
        settings.put("ToolStrip", True)
    if last != current:
        settings.put("LastVersion", current)
