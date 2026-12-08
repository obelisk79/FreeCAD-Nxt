"""Every command FreeCAD has, for the tool strip's drawer.

Membership comes from each workbench's declared toolbars; "Global" is
what every such workbench shows. Commands that are on no toolbar yet
(Sketcher's, outside a sketch) have no QAction: they get a stand-in that
runs the command by name, drawn from the command's pixmap. Commands of
workbenches not loaded this session come from the cache of earlier ones
(command_cache.py); their stand-ins load the workbench before running.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui

from ..core.qt import QtCore, QtGui
from ..tools import outside_binder
from . import command_cache
from .command_cache import Cached
from .models import plain

ALL = "all"
GLOBAL = "global"

#: Fuzzy-match points: a letter found, one right after the last, one
#: starting a word, and a hit in the first letter.
HIT, RUN, WORD_START, FIRST = 1, 4, 6, 8


@dataclass(frozen=True)
class Command:
    """One command as the drawer lists it."""

    key: str
    text: str
    tip: str
    pixmap: str
    groups: frozenset[str]
    #: Not registered this session: listed from the cache.
    cached: bool = False
    #: The cached icon, a PNG data URL, for a cached command.
    icon_url: str = ""


def score(query: str, text: str) -> int | None:
    """How well `query`'s letters appear in order in `text`; None if not.

    "pdpad" finds "PartDesign_Pad"; matches at word starts and in runs
    score higher.
    """
    query, text = query.lower().replace(" ", ""), text.lower()
    if not query:
        return 0
    total, at, last = 0, 0, -2
    for letter in query:
        found = text.find(letter, at)
        if found < 0:
            return None
        total += HIT
        if found == last + 1:
            total += RUN
        if found == 0:
            total += FIRST
        elif not text[found - 1].isalnum():
            total += WORD_START
        last, at = found, found + 1
    return total


def _searchable(command: Command) -> str:
    # Word starts in CamelCase command names count as words.
    spaced = "".join(" " + c if c.isupper() else c for c in command.key)
    return "%s %s" % (command.text, spaced.replace("_", " "))


#: Tiers by how the query meets a command's name, above any scattered
#: match: typing a name finds it first ("Pad" is Pad, not Plunge Milling,
#: whose letters also run p, a, d with more word starts).
EXACT, PREFIX, WORD, INSIDE = 4000, 3000, 2000, 1000


def rank(query: str, command: Command) -> int | None:
    """How well `query` finds `command`, higher first; None if not."""
    wanted = " ".join(query.lower().split())
    name = command.text.lower()
    if not wanted:
        return 0
    if name == wanted:
        return EXACT
    if name.startswith(wanted):
        return PREFIX - len(name)
    words = [w for w in name.replace("-", " ").split() if w]
    if any(" ".join(words[i:]).startswith(wanted)
           for i in range(1, len(words))):
        return WORD - len(name)
    found = name.find(wanted)
    if found >= 0:
        return INSIDE - found
    return score(query, _searchable(command))


def search(commands: Iterable[Command], query: str,
           group: str) -> list[Command]:
    """The commands in `group` matching `query`, best first."""
    chosen = [c for c in commands if group == ALL or group in c.groups]
    if not query.strip():
        return sorted(chosen, key=lambda c: c.text.lower())
    scored = [(s, c) for c in chosen
              if (s := rank(query, c)) is not None]
    scored.sort(key=lambda pair: (-pair[0], pair[1].text.lower()))
    return [c for _s, c in scored]


def _toolbar_items(workbench: Any) -> dict[str, list[str]]:
    try:
        return dict(workbench.getToolbarItems())
    except Exception:  # noqa: BLE001 - a workbench not set up yet
        return {}


def _info(command: Any) -> dict[str, Any] | None:
    try:
        return dict(command.getInfo())
    except Exception:  # noqa: BLE001 - a command without info
        return None


def _membership() -> tuple[dict[str, set[str]], list[tuple[str, str]]]:
    """Command -> workbenches showing it, and (name, label) of each."""
    members: dict[str, set[str]] = {}
    groups: list[tuple[str, str]] = []
    for name, workbench in Gui.listWorkbenches().items():
        items = _toolbar_items(workbench)
        if not items:
            continue
        groups.append((name, str(getattr(workbench, "MenuText", name))))
        for commands in items.values():
            for command in commands:
                members.setdefault(command, set()).add(name)
    return members, groups


def read() -> tuple[list[Command], list[tuple[str, str]]]:
    """Every command, and the drawer's filters as (id, label)."""
    members, groups = _membership()
    everywhere = {name for name, _label in groups}
    commands: list[Command] = []
    for key in Gui.listCommands():  # type: ignore[attr-defined]  # stubs
        command = Gui.Command.get(key)
        info = None if command is None else _info(command)
        if info is None:
            continue
        shown_in = members.get(key, set())
        group_ids = set(shown_in)
        if everywhere and shown_in >= everywhere:
            group_ids.add(GLOBAL)
        commands.append(Command(
            key, plain(str(info.get("menuText") or key)),
            str(info.get("toolTip") or ""), str(info.get("pixmap") or ""),
            frozenset(group_ids)))
    groups.sort(key=lambda group: group[1].lower())
    return commands, [(ALL, "All"), (GLOBAL, "Global"), *groups]


def installed() -> set[str]:
    """Every workbench FreeCAD knows, loaded or not."""
    try:
        return set(Gui.listWorkbenches())
    except Exception:  # noqa: BLE001 - FreeCAD's list
        return set()


def indexed_now() -> set[str]:
    """The workbenches whose toolbar commands are all registered.

    Loaded this session: reading the commands now finds every one of
    theirs. Before it loads, a workbench declares no toolbars, or names
    commands FreeCAD does not have yet.
    """
    try:
        registered = set(Gui.listCommands())  # type: ignore[attr-defined]
        workbenches = Gui.listWorkbenches()
    except Exception:  # noqa: BLE001 - FreeCAD's lists
        return set()
    done = set()
    for name, workbench in workbenches.items():
        items = _toolbar_items(workbench)
        keys = {k for commands in items.values() for k in commands}
        if keys and keys <= registered:
            done.add(name)
    return done


@dataclass(frozen=True)
class Merged:
    """What with_cache found: everything to list, and the cache's state."""

    commands: list[Command]
    groups: list[tuple[str, str]]
    cached: dict[str, Cached]
    #: Installed workbenches whose commands are not all known yet.
    unindexed: frozenset[str]


def with_cache(commands: list[Command], groups: list[tuple[str, str]],
               icon_url: Callable[[Command], str],
               cached: dict[str, Cached] | None = None,
               labels: dict[str, str] | None = None,
               write: bool = True, *,
               done: set[str] | None = None,
               present: set[str] | None = None,
               fresh_version: bool | None = None) -> Merged:
    """The live commands, those of earlier sessions after, and the cache.

    The cache learns the live commands (an icon is drawn only for a new
    or changed one) and is saved when it changed. `groups` gains the
    cached commands' workbenches it lacks. A cache made with another
    FreeCAD version starts afresh; commands of workbenches no longer
    installed (`present`) are dropped. `done`: the workbenches loaded
    this session (indexed_now).
    """
    if fresh_version is None:
        fresh_version = command_cache.made_with() not in (
            "", command_cache.freecad_version())
    present = installed() if present is None else set(present)
    done = indexed_now() if done is None else set(done)
    cached = command_cache.load() if cached is None else dict(cached)
    names: dict[str, str] = command_cache.labels() if labels is None \
        else dict(labels)
    before = set() if fresh_version else command_cache.indexed()
    changed = fresh_version
    if fresh_version:
        cached, names = {}, {}
    if present:
        gone = [k for k, c in cached.items()
                if c.workbench and c.workbench not in present]
        for key in gone:
            del cached[key]
        changed |= bool(gone)
        before &= present
    indexed = before | done
    changed |= indexed != before
    known = {name for name, _label in groups if name not in (ALL, GLOBAL)}
    for command in commands:
        workbench = "" if GLOBAL in command.groups else \
            command_cache.workbench_of(command.groups, known)
        old = cached.get(command.key)
        same_icon = old is not None and old.icon \
            and old.pixmap == command.pixmap
        fresh = Cached(command.key, command.text, command.tip,
                       command.pixmap, command.groups, workbench,
                       old.icon if same_icon and old is not None
                       else icon_url(command))
        if fresh != old:
            cached[command.key] = fresh
            changed = True
    for name, label in groups:
        if name not in (ALL, GLOBAL) and names.get(name) != label:
            names[name] = label
            changed = True
    if changed and write:
        command_cache.save(cached.values(), names, indexed)
    live = {c.key for c in commands}
    extra = [Command(c.key, c.text, c.tip, c.pixmap, c.groups, cached=True,
                     icon_url=c.icon)
             for c in cached.values() if c.key not in live]
    listed = {name for name, _label in groups}
    wanted = sorted({g for c in extra for g in c.groups
                     if g not in listed and g not in (ALL, GLOBAL)},
                    key=lambda g: str(names.get(g) or g).lower())
    head = [g for g in groups if g[0] in (ALL, GLOBAL)]
    rest = sorted([g for g in groups if g[0] not in (ALL, GLOBAL)]
                  + [(g, names.get(g, g)) for g in wanted],
                  key=lambda g: g[1].lower())
    unindexed = frozenset(present - indexed) if present else frozenset()
    return Merged(commands + extra, head + rest, cached, unindexed)


def icon_from_url(url: str) -> QtGui.QIcon:
    """A QIcon from a PNG data URL (a cached command's icon)."""
    prefix = "data:image/png;base64,"
    if not url.startswith(prefix):
        return QtGui.QIcon()
    pixmap = QtGui.QPixmap()
    pixmap.loadFromData(QtCore.QByteArray.fromBase64(
        url[len(prefix):].encode("ascii")), "PNG")
    return QtGui.QIcon(pixmap) if not pixmap.isNull() else QtGui.QIcon()


def live_action(key: str) -> Any:
    """The command's own QAction, if FreeCAD has made one."""
    command = Gui.Command.get(key)
    actions = command.getAction() if command is not None else None
    if isinstance(actions, (list, tuple)):
        return actions[0] if actions else None
    return actions


def group_actions(key: str) -> list[Any]:
    """The member actions of a FreeCAD group command; none if not a group.

    A group's getAction() lists its members, each named for its own
    command; a plain command's lists itself.
    """
    command = Gui.Command.get(key)
    actions = command.getAction() if command is not None else None
    if not isinstance(actions, (list, tuple)):
        return []
    members = [a for a in actions if a.objectName() != key]
    return members if members and len(members) == len(actions) else []


def menu_text(key: str) -> str:
    command = Gui.Command.get(key)
    info = _info(command) if command is not None else None
    return plain(str((info or {}).get("menuText") or key))


def icon(key: str, pixmap: str) -> QtGui.QIcon:
    """The command's icon: its action's, else looked up by pixmap name."""
    action = live_action(key)
    if action is not None and not action.icon().isNull():
        return action.icon()
    finder = getattr(Gui, "getIcon", None)
    if finder is not None and pixmap:
        with_icon = finder(pixmap)
        if isinstance(with_icon, QtGui.QIcon) and not with_icon.isNull():
            return with_icon
    for path in (":/icons/%s.svg" % pixmap, pixmap):
        if pixmap and QtCore.QFile.exists(path):
            return QtGui.QIcon(path)
    return QtGui.QIcon()


class StandIns(QtCore.QObject):
    """QActions for commands FreeCAD has not made one for yet.

    A command of a workbench not loaded this session gets one from the
    cache, which loads the workbench before running it.
    """

    def __init__(self, parent: QtCore.QObject | None = None,
                 cached: Callable[[str], Cached | None] = lambda _k: None
                 ) -> None:
        super().__init__(parent)
        self._made: dict[str, QtGui.QAction] = {}
        self._cached = cached

    def action(self, key: str) -> Any:
        """The command's live action, else a stand-in; None if no command."""
        live = live_action(key)
        if live is not None:
            return live
        command = Gui.Command.get(key)
        if key in self._made and (command is None
                                  or self._made[key].property("cached")
                                  is not True):
            return self._made[key]
        if command is None:
            return self._from_cache(key)
        info = command.getInfo()
        stand_in = QtGui.QAction(
            icon(key, str(info.get("pixmap") or "")),
            plain(str(info.get("menuText") or key)), self)
        stand_in.setObjectName(key)
        stand_in.setToolTip(str(info.get("toolTip") or ""))
        stand_in.triggered.connect(_runner(key))
        self._made[key] = stand_in
        return stand_in

    def _from_cache(self, key: str) -> Any:
        found = self._cached(key)
        if found is None:
            return None
        stand_in = QtGui.QAction(icon_from_url(found.icon), found.text, self)
        stand_in.setObjectName(key)
        stand_in.setToolTip(found.tip)
        stand_in.setProperty("cached", True)
        stand_in.triggered.connect(_loading_runner(found))
        self._made[key] = stand_in
        return stand_in


def _loading_runner(found: Cached) -> Callable[[], None]:
    """Load the command's workbench, then run it once FreeCAD settles."""
    def run(*_args: Any) -> None:
        try:
            if found.workbench:
                Gui.activateWorkbench(found.workbench)
        except Exception:  # noqa: BLE001 - must not reach Qt's event loop
            App.Console.PrintError("Nxt: could not load %s\n"
                                   % found.workbench)
            return
        QtCore.QTimer.singleShot(0, _runner(found.key))
    return run


def _runner(key: str) -> Callable[[], None]:
    def run(*_args: Any) -> None:
        try:
            outside_binder.before(key)
            Gui.runCommand(key)
        except Exception:  # noqa: BLE001 - must not reach Qt's event loop
            App.Console.PrintError("Nxt: could not run %s\n" % key)
    return run
