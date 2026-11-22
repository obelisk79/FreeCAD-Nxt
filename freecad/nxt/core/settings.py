"""Panel state that survives a restart, in FreeCAD's parameter store.

The dock is created after Qt and FreeCAD's overlay manager restore layout,
so its placement and overlay state must be recorded here.
"""

from __future__ import annotations

import traceback
from typing import Any

import FreeCAD as App

GROUP = "User parameter:BaseApp/Preferences/Mod/Nxt"

DEFAULTS: dict[str, bool | int | float | str] = {
    # First run only: the panel tabs itself beside the stock tree once.
    "Configured": False,
    "Visible": True,
    "Overlay": False,
    # Overlay came from FreeCAD's manager, not the panel's toggle.
    "HostOverlay": False,
    "Floating": False,
    "DockArea": 1,          # Qt.LeftDockWidgetArea
    "FloatX": 0,
    "FloatY": 0,
    "FloatWidth": 0,
    "FloatHeight": 0,
    # "expression" (timeline) or "nested" (the classic tree).
    "PartLayout": "expression",
    # The tree's quick settings; see prefs.py for the values each takes.
    "RowDensity": "normal",
    "ReferenceChips": "problems",
    "UnderConstrainedMarks": True,
    "RowToolTips": True,
    # "nxt" (drawn in the 3D view) or "freecad".
    "OverlayMode": "nxt",
    "ViewOverlay": False,
    # FreeCAD's menus in a logo button; the menu bar hidden (not macOS).
    # Off unless chosen: renamed from "MenuInToolbar", which was on by
    # default, so values saved under that name no longer count.
    "MenuButton": False,
    # FreeCAD's own "Auto expand tree item" (see SHARED).
    "FollowSelection": True,
    "EditOnDoubleClick": True,
    "AttachSketchByPoints": True,
    "SnapToFaces": True,
    "RepairProfiles": True,
    # Nxt dynamic toolbars: QML strips in place of FreeCAD's toolbars
    # (toolbars/strip.py).
    "ToolStrip": True,
    # The last Nxt version run with this FreeCAD profile ("" before
    # 0.7.32, which began recording it): app/upgrade.py.
    "LastVersion": "",
    # JSON: the tool strip's order per workbench (toolbars/layouts.py).
    "ToolStripLayouts": "",
    # The top strip's first row's icon size in pixels; 0 follows
    # FreeCAD's toolbars.
    "ToolStripIconSize": 0,
    # Every other row's icon size, side strips' too; 0 as above.
    "ToolStripOtherIconSize": 0,
    # What ("first-row,left,right") is the same in every workbench.
    "ToolStripLocked": "",
    # A new sketch, container or feature opens in rename.
    "AutoRename": True,
    # Look for addon updates after startup (app/update_check.py).
    "CheckAddonUpdates": True,
    # JSON of the Report view pop-up settings the check turned off.
    "QuietOriginals": "",
    "GizmoDefaultsApplied": False,
    # Before 2026-10: JSON of the drag settings the defaults replaced.
    "GizmoOriginals": "",
    # JSON of every FreeCAD value Nxt wrote and what it replaced
    # (gizmos.py), put back when Nxt is disabled or removed.
    "ForeignOriginals": "",
    "FloatingValues": True,
    "TreeEditHidesHandles": False,
    "TreeLines": True,
    "DetailAutoShow": False,
    "DetailStrip": False,
    "HighlightRelated": True,
    "DependencyArrows": False,
    # Which relationship hints the user has learned (tree/hints.py).
    "RelationHints": "",
    # Quick Mass at the bottom of the 3D view (ui/quick_mass.py).
    "QuickMass": True,
    "QuickMassMaterial": "Steel-Generic",
    # kg/m³, used when the material is "Custom".
    "QuickMassDensity": 1000.0,
    "QuickMassUnits": "Internal",
    # Strip width: percent of screen, floored at HeaderMinWidth pixels.
    "HeaderMaxPercent": 18,
    "HeaderMinWidth": 220,
    # Real-time ambient occlusion in the 3D views
    # (tools/ambient_occlusion.py); the choices are listed there.
    "AmbientOcclusion": True,
    "AOQuality": "medium",
    "AOIntensity": 1.0,
    # Model units; 0 is automatic, from the size of the model.
    "AORadius": 0.0,
    # The automatic radius, as a percentage of the model's diagonal.
    "AOSpread": 14.0,
    # How far, in pixels, the edge of the lines' mask is blended into the
    # shading around it; 0 is a hard edge.
    "AOEdgeBlend": 2.25,
    "AOTemporal": True,
    # Troubleshooting: each, off, takes one part of the effect out, to
    # find the one that crashes FreeCAD on some systems.
    "AOInSketchEdit": True,
    "AOLineMask": True,
    "AOSharedContext": True,
    "AOWhileNavigating": "keep",
    # Milliseconds the camera stays still before a paused effect returns.
    "AOResumeDelay": 250,
    # Sketcher's constraint drawings replaced by Nxt's in sketch edit;
    # which relation pills show: "always", "contextual" or "off".
    "SketchRelationOverlay": True,
    "SketchRelations": "always",
    # The constraint overlay's pills, as a multiple of the chip size.
    "SketchPillScale": 1.3,
    # Nxt draws a sketch's constraints in edit; off, Sketcher does.
    "SketchNxtStyle": True,
    # Sketch edit display, tried from the sketch pill: the section's cap
    # hatched or plain, and shown at all; the other shapes muted to one
    # grey of this lightness 0-1; Nxt style's point size, in pixels.
    "SketchCapHatched": True,
    "SketchCapShown": True,
    # The cap solid, not showing the model behind it through.
    "SketchCapOpaque": True,
    "SketchModelMuted": True,
    # Below 0: by the theme (sketch_display.model_lightness).
    "SketchModelLightness": -1.0,
    "SketchPointSize": 5,
    # FreeCAD's View/MarkerSize while Nxt's point size is in use; -1 none.
    "SketchSavedMarkerSize": -1,
    # Inspector geometry; a size of 0 means never placed.
    "InspectorPinned": False,
    # Docked on the main window's right instead of floating.
    "InspectorDocked": False,
    "InspectorTable": False,
    # The inspector lives in the Tasks panel, not a floating window
    # (tools/tasks_inspector.py).
    "InspectorInTasks": False,
    "InspectorX": 0,
    "InspectorY": 0,
    "InspectorWidth": 0,
    "InspectorHeight": 0,
    # Which defaults this installation has (DEFAULTS_VERSION).
    "DefaultsVersion": 0,
    # JSON list of FreeCAD's docks a fresh install hid (the stock tree and
    # property view), shown again when Nxt is disabled or removed.
    "HiddenStockDocks": "",
}

#: Raised with each change of defaults that existing installs keep.
DEFAULTS_VERSION = 2
#: The defaults before version 2: an installation from before keeps them
#: for every setting it never changed (keep_earlier_defaults).
EARLIER_DEFAULTS: dict[str, bool | int | float | str] = {
    "TreeLines": False,
    "DetailStrip": True,
    "HighlightRelated": False,
    "QuickMass": False,
    "AutoRename": False,
    "AmbientOcclusion": False,
}

#: Nxt has never run here (no settings) as this FreeCAD started; set by
#: init_gui before anything writes one.
fresh = False


#: Settings that are FreeCAD's own: key -> (group, name). Nxt's page
#: edits them in place, so both preference pages show one value.
SHARED: dict[str, tuple[str, str]] = {
    "FollowSelection": ("User parameter:BaseApp/Preferences/TreeView",
                        "SyncSelection"),
}


def _params(key: str) -> tuple[Any, str]:
    group, name = SHARED.get(key, (GROUP, key))
    return App.ParamGet(group), name


#: bool before int: bool is a subclass of int, so the order matters.
_ACCESSORS: tuple[tuple[type, str, str], ...] = (
    (bool, "GetBool", "SetBool"),
    (int, "GetInt", "SetInt"),
    (float, "GetFloat", "SetFloat"),
    (str, "GetString", "SetString"),
)


def _accessor(default: object) -> tuple[type, str, str]:
    for kind, getter, setter in _ACCESSORS:
        if isinstance(default, kind):
            return kind, getter, setter
    return str, "GetString", "SetString"


def get(key: str) -> Any:
    """Read one setting, falling back to its default on any error."""
    default = DEFAULTS[key]
    _kind, getter, _setter = _accessor(default)
    try:
        params, name = _params(key)
        return getattr(params, getter)(name, default)
    except Exception:
        App.Console.PrintError("Nxt: could not read preference %r\n" % key)
        return default


#: Set once Nxt's settings are deleted at uninstall, so the still-running
#: addon does not write them back.
removed = False


def put(key: str, value: object) -> None:
    if removed:
        return
    kind, _getter, setter = _accessor(DEFAULTS[key])
    try:
        params, name = _params(key)
        getattr(params, setter)(name, kind(value))
    except Exception:
        App.Console.PrintError("Nxt: could not write preference %r\n" % key)
        App.Console.PrintError(traceback.format_exc())


def stored(key: str) -> bool:
    """Whether `key` has a value of its own, not its default."""
    try:
        params, name = _params(key)
        return any(entry[1] == name for entry in params.GetContents() or ())
    except Exception:
        return False


def keep_earlier_defaults() -> None:
    """New defaults are for new installs: an earlier one keeps its own.

    Each setting it never changed is pinned to the default it had; once.
    """
    if get("DefaultsVersion") >= DEFAULTS_VERSION:
        return
    if not fresh:
        for key, value in EARLIER_DEFAULTS.items():
            if not stored(key):
                put(key, value)
    put("DefaultsVersion", DEFAULTS_VERSION)
