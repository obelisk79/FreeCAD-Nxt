"""The tree's preferences: the quick panel under the gear, and the page."""

from __future__ import annotations

import weakref
from typing import Any

import FreeCAD as App

from .. import resources
from ..app import menu_button
from ..app.i18n import follow, translate
from ..app.version import __version__
from ..core import settings
from ..core.qt import QtCore, QtGui, QtWidgets
from ..tools import gizmos

#: The page's group in FreeCAD's Preferences dialog.
GROUP = "FreeCAD-Nxt"

#: What the quick panel offers. The page offers these and more.
QUICK = ("PartLayout", "RowDensity", "ReferenceChips",
         "EditOnDoubleClick", "DependencyArrows", "HighlightRelated",
         "DetailStrip", "DetailAutoShow", "TreeLines", "RepairProfiles",
         "OverlayMode", "QuickMass", "AutoRename", "ToolStrip",
         "AmbientOcclusion")

#: Settings the theme reads: changing one restyles the panel.
_VIEW = frozenset({"RowDensity", "ReferenceChips", "UnderConstrainedMarks",
                   "RowToolTips", "TreeLines",
                   "HeaderMaxPercent", "HeaderMinWidth"})
#: Settings the snapshot reads: changing one rebuilds it.
_SNAPSHOT = frozenset({"PartLayout", "DependencyArrows"})
#: Ambient occlusion's troubleshooting switches: each, off, takes one
#: part of the effect out.
DIAGNOSTICS = ("AOInSketchEdit", "AOLineMask", "AOSharedContext")
#: The 3D views' ambient occlusion (tools/ambient_occlusion.py).
OCCLUSION = ("AmbientOcclusion", "AOQuality", "AOIntensity", "AORadius",
             "AOSpread", "AOEdgeBlend",
             "AOTemporal", "AOWhileNavigating",
             "AOResumeDelay", *DIAGNOSTICS)

#: Every value a choice setting may take, in the order it is offered.
CHOICES: dict[str, tuple[str, ...]] = {
    "PartLayout": ("expression", "nested"),
    "RowDensity": ("compact", "normal", "roomy"),
    "ReferenceChips": ("problems", "all", "none"),
    "OverlayMode": ("freecad", "nxt"),
    "AOQuality": ("low", "medium", "high"),
    "AOWhileNavigating": ("keep", "reduce", "pause"),
}

_live: weakref.WeakSet[Preferences] = weakref.WeakSet()


def apply(keys: set[str] | frozenset[str]) -> None:
    """Bring the open panel, and every `prefs`, in line with the store."""
    from ..tree import panel
    dock = panel.instance()
    if dock is not None:
        if keys & _VIEW:
            dock.refresh_theme()
        if "OverlayMode" in keys:
            dock.apply_overlay_mode()
        if keys & _SNAPSHOT:
            bridge = panel.bridge()
            if bridge is not None:
                bridge.rebuild()
        if "HighlightRelated" in keys:
            bridge = panel.bridge()
            if bridge is not None:
                bridge.refresh_related()
        if keys & {"DetailAutoShow", "InspectorInTasks"}:
            bridge = panel.bridge()
            if bridge is not None:
                bridge.refresh_auto_detail()
        if "DetailStrip" in keys:
            bridge = panel.bridge()
            if bridge is not None:
                bridge.refresh_detail_strip()
    if menu_button.SETTING in keys:
        menu_button.apply()
    if "InspectorDocked" in keys:
        from ..inspector import host
        host.follow_dock_setting()
    if "InspectorInTasks" in keys:
        from ..app import services
        live = services.instance()
        if live is not None:
            live.tasks_inspector_changed()
    if "QuickMass" in keys:
        from ..app import services
        live = services.instance()
        if live is not None:
            live.quick_mass_changed()
    if "ToolStrip" in keys:
        from ..app import services
        live = services.instance()
        if live is not None:
            live.tool_strip_changed()
    if keys & set(OCCLUSION):
        from ..app import services
        live = services.instance()
        if live is not None:
            live.ambient_occlusion_changed()
    for prefs in list(_live):
        prefs.changed.emit()


def open_page() -> None:
    import FreeCADGui as Gui
    Gui.showPreferences(GROUP, 0)


class Preferences(QtCore.QObject):
    """The quick panel's view of the settings."""

    changed = QtCore.Signal()

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        _live.add(self)

    # PySide spells QVariantMap as a string; its stubs expect a type.
    @QtCore.Property("QVariantMap", notify=changed)  # type: ignore[arg-type]
    def values(self) -> dict[str, Any]:
        return {key: settings.get(key) for key in QUICK}

    @QtCore.Property(str, constant=True)  # type: ignore[arg-type]
    def version(self) -> str:
        return __version__

    @QtCore.Slot(str, "QVariant")
    def set(self, key: str, value: Any) -> None:
        if key not in QUICK:
            return
        if key in CHOICES and value not in CHOICES[key]:
            return
        if settings.get(key) == value:
            return
        settings.put(key, value)
        apply({key})

    @QtCore.Slot()
    def openPage(self) -> None:  # noqa: N802 - QML API
        # Deferred: a modal opened under the closing click would eat it.
        QtCore.QTimer.singleShot(0, open_page)


# -- the Preferences page --

def _labels() -> dict[str, dict[str, str]]:
    return {
        "PartLayout": {
            "expression": translate("Nxt", "Expression rows"),
            "nested": translate("Nxt", "Nested"),
        },
        "RowDensity": {
            "compact": translate("Nxt", "Compact"),
            "normal": translate("Nxt", "Normal"),
            "roomy": translate("Nxt", "Roomy"),
        },
        "ReferenceChips": {
            "problems": translate("Nxt", "Problems only"),
            "all": translate("Nxt", "All"),
            "none": translate("Nxt", "None"),
        },
    }


class NxtPreferencesPage:
    """Edit > Preferences > FreeCAD-Nxt.

    Named apart from other addons' pages: FreeCAD keys Python pages by
    class name, and Assembly's is also called PreferencesPage.
    """

    def __init__(self) -> None:
        self.form = QtWidgets.QWidget()
        #: FollowSelection as loaded, to tell an edit on this page.
        self._followed = bool(settings.DEFAULTS["FollowSelection"])
        self.form.setWindowTitle(translate("Nxt", "Model panel"))
        self.form.setWindowIcon(QtGui.QIcon(str(resources.LOGO)))
        follow(self.form)
        outer = QtWidgets.QVBoxLayout(self.form)

        tree = QtWidgets.QGroupBox(translate("Nxt", "Tree"), self.form)
        layout = QtWidgets.QFormLayout(tree)
        labels = _labels()
        self._choices: dict[str, QtWidgets.QComboBox] = {}
        for key, text in (
                ("PartLayout", translate("Nxt", "Tree structure")),
                ("RowDensity", translate("Nxt", "Row density")),
                ("ReferenceChips", translate("Nxt", "Reference chips"))):
            box = QtWidgets.QComboBox(tree)
            for value in CHOICES[key]:
                box.addItem(labels[key][value], value)
            layout.addRow(text, box)
            self._choices[key] = box
        self._marks = QtWidgets.QCheckBox(
            translate("Nxt", "Mark under-constrained sketches"), tree)
        layout.addRow(self._marks)
        self._tips = QtWidgets.QCheckBox(
            translate("Nxt", "Show tooltips on the tree's rows"), tree)
        layout.addRow(self._tips)
        self._follow = QtWidgets.QCheckBox(
            translate("Nxt", "Show objects picked in the 3D view"), tree)
        layout.addRow(self._follow)
        self._dbl = QtWidgets.QCheckBox(translate(
            "Nxt", "Double-click a face to edit the feature that made it"),
            tree)
        layout.addRow(self._dbl)
        self._repair = QtWidgets.QCheckBox(translate(
            "Nxt", "Auto repair 'Wire not closed' errors"), tree)
        layout.addRow(self._repair)
        self._rename = QtWidgets.QCheckBox(translate(
            "Nxt", "Rename new sketches, containers and features"), tree)
        self._rename.setToolTip(translate(
            "Nxt", "When a new object's edit closes (or a container is "
                   "made), its name opens for editing in the tree."))
        layout.addRow(self._rename)
        self._tool_strip = QtWidgets.QCheckBox(translate(
            "Nxt", "Nxt dynamic toolbars"), tree)
        self._tool_strip.setToolTip(translate(
            "Nxt", "Nxt's toolbars in place of FreeCAD's: each command "
                   "on its own, arranged per workbench in edit mode."))
        layout.addRow(self._tool_strip)
        self._attach = QtWidgets.QCheckBox(translate(
            "Nxt", "Attach a new sketch to three picked points without "
                   "asking"), tree)
        self._attach.setToolTip(translate(
            "Nxt", "Three points, or a straight edge and a point, give "
                   "the sketch's plane.\nHold Shift to get the attachment "
                   "dialog anyway."))
        layout.addRow(self._attach)
        self._arrows = QtWidgets.QCheckBox(translate(
            "Nxt", "Show the selection's dependencies as arrows"), tree)
        layout.addRow(self._arrows)
        self._related = QtWidgets.QCheckBox(translate(
            "Nxt", "Highlight the objects related to the selection"), tree)
        layout.addRow(self._related)
        self._lines = QtWidgets.QCheckBox(translate(
            "Nxt", "Show tree lines"), tree)
        layout.addRow(self._lines)
        self._detail_strip = QtWidgets.QCheckBox(translate(
            "Nxt", "Show detail strips under rows"), tree)
        layout.addRow(self._detail_strip)
        self._auto_detail = QtWidgets.QCheckBox(translate(
            "Nxt", "Show a row's details when it is clicked"), tree)
        layout.addRow(self._auto_detail)
        self._in_tasks = QtWidgets.QCheckBox(translate(
            "Nxt", "Show properties in the Tasks panel (experimental)"),
            tree)
        self._in_tasks.setToolTip(translate(
            "Nxt", "The selection's properties sit under the workbench's "
                   "boxes in the Tasks panel, in place of the floating "
                   "inspector and the row details shown on a click."))
        layout.addRow(self._in_tasks)
        outer.addWidget(tree)

        panel = QtWidgets.QGroupBox(translate("Nxt", "Panel"), self.form)
        layout = QtWidgets.QFormLayout(panel)
        self._visible = QtWidgets.QCheckBox(
            translate("Nxt", "Open the model panel at startup"), panel)
        layout.addRow(self._visible)
        self._percent = QtWidgets.QSpinBox(panel)
        self._percent.setRange(10, 60)
        self._percent.setSuffix(" %")
        layout.addRow(translate("Nxt", "Header and detail strip, widest"),
                      self._percent)
        self._min_width = QtWidgets.QSpinBox(panel)
        self._min_width.setRange(120, 600)
        self._min_width.setSuffix(" px")
        layout.addRow(translate("Nxt", "…but never narrower than"),
                      self._min_width)
        self._pinned = QtWidgets.QCheckBox(
            translate("Nxt", "Keep the Property Inspector open (pinned)"),
            panel)
        layout.addRow(self._pinned)
        self._docked = QtWidgets.QCheckBox(translate(
            "Nxt", "Dock the Property Inspector on the right"), panel)
        self._docked.setToolTip(translate(
            "Nxt", "It steps aside while a task panel is open."))
        layout.addRow(self._docked)
        self._updates = QtWidgets.QCheckBox(translate(
            "Nxt", "Check installed addons for updates at startup"), panel)
        self._updates.setToolTip(translate(
            "Nxt", "Uses the Addon Manager's check, once per session, and "
                   "lists any updates to review and apply."))
        layout.addRow(self._updates)
        self._menu_button = QtWidgets.QCheckBox(translate(
            "Nxt", "Menus in a FreeCAD button, menu bar hidden"), panel)
        self._menu_button.setToolTip(translate(
            "Nxt", "The menus open from the FreeCAD logo, first on the "
                   "toolbars. Shortcuts keep working."))
        self._menu_button.setVisible(menu_button.supported())
        layout.addRow(self._menu_button)
        outer.addWidget(panel)

        # FreeCAD's own gizmo preferences, which no FreeCAD page shows.
        drag = QtWidgets.QGroupBox(
            translate("Nxt", "3D drag handles"), self.form)
        layout = QtWidgets.QFormLayout(drag)
        self._plain = QtWidgets.QComboBox(drag)
        self._plain.addItem(translate("Nxt", "Fine steps"), "fine")
        self._plain.addItem(translate("Nxt", "Coarse steps"), "coarse")
        layout.addRow(translate("Nxt", "A plain drag moves in"), self._plain)
        self._key = QtWidgets.QComboBox(drag)
        for key, text in (("ctrl", "Ctrl"), ("shift", "Shift"),
                          ("alt", "Alt")):
            self._key.addItem(text, key)
        layout.addRow(translate("Nxt", "Hold to switch steps"), self._key)
        self._step = QtWidgets.QDoubleSpinBox(drag)
        self._step.setRange(0.001, 1000.0)
        self._step.setDecimals(3)
        self._step.setSuffix(" mm")
        self._step.setToolTip(translate(
            "Nxt", "Kept with FreeCAD's dialog history: another tool, "
                   "such as Transform, may change it."))
        layout.addRow(translate("Nxt", "Fine step"), self._step)
        self._coarse = QtWidgets.QCheckBox(
            translate("Nxt", "Coarse steps"), drag)
        layout.addRow(self._coarse)
        self._linear = QtWidgets.QSpinBox(drag)
        self._linear.setRange(1, 100)
        self._linear.setPrefix("× ")
        self._linear_note = QtWidgets.QLabel(drag)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._linear)
        row.addWidget(self._linear_note, 1)
        layout.addRow(translate("Nxt", "Coarse step"), row)
        self._rotation = QtWidgets.QSpinBox(drag)
        self._rotation.setRange(1, 100)
        self._rotation.setPrefix("× ")
        layout.addRow(translate("Nxt", "Coarse rotation step"),
                      self._rotation)
        self._floating = QtWidgets.QCheckBox(translate(
            "Nxt", "Show the value beside the arrow while dragging"), drag)
        layout.addRow(self._floating)
        self._no_handles = QtWidgets.QCheckBox(translate(
            "Nxt", "No drag handles when a feature is edited from the tree"),
            drag)
        self._no_handles.setToolTip(translate(
            "Nxt", "Double-clicking a feature's row opens it without the "
                   "handles.\nA new feature still gets them."))
        layout.addRow(self._no_handles)
        self._snap = QtWidgets.QCheckBox(translate(
            "Nxt", "Snap a dragged length to parallel faces"), drag)
        self._snap.setToolTip(translate(
            "Nxt", "Pad and Pocket lengths stop on a face square to the "
                   "arrow.\nHold Alt while dragging to pass through."))
        layout.addRow(self._snap)
        for signal in (self._step.valueChanged, self._linear.valueChanged):
            signal.connect(self._update_note)
        self._coarse.toggled.connect(self._linear.setEnabled)
        self._coarse.toggled.connect(self._rotation.setEnabled)
        outer.addWidget(drag)

        reset = QtWidgets.QPushButton(
            translate("Nxt", "Reset to defaults"), self.form)
        reset.clicked.connect(self._reset)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(reset)
        outer.addLayout(row)
        outer.addStretch(1)

    # FreeCAD calls these two by name.
    def loadSettings(self) -> None:  # noqa: N802
        for key, box in self._choices.items():
            index = box.findData(settings.get(key))
            box.setCurrentIndex(max(0, index))
        self._marks.setChecked(bool(settings.get("UnderConstrainedMarks")))
        self._tips.setChecked(bool(settings.get("RowToolTips")))
        self._followed = bool(settings.get("FollowSelection"))
        self._follow.setChecked(self._followed)
        self._dbl.setChecked(bool(settings.get("EditOnDoubleClick")))
        self._repair.setChecked(bool(settings.get("RepairProfiles")))
        self._rename.setChecked(bool(settings.get("AutoRename")))
        self._tool_strip.setChecked(bool(settings.get("ToolStrip")))
        self._attach.setChecked(bool(settings.get("AttachSketchByPoints")))
        self._arrows.setChecked(bool(settings.get("DependencyArrows")))
        self._related.setChecked(bool(settings.get("HighlightRelated")))
        self._detail_strip.setChecked(bool(settings.get("DetailStrip")))
        self._auto_detail.setChecked(bool(settings.get("DetailAutoShow")))
        self._in_tasks.setChecked(bool(settings.get("InspectorInTasks")))
        self._lines.setChecked(bool(settings.get("TreeLines")))
        self._visible.setChecked(bool(settings.get("Visible")))
        self._percent.setValue(int(settings.get("HeaderMaxPercent")))
        self._min_width.setValue(int(settings.get("HeaderMinWidth")))
        self._pinned.setChecked(bool(settings.get("InspectorPinned")))
        self._docked.setChecked(bool(settings.get("InspectorDocked")))
        self._updates.setChecked(bool(settings.get("CheckAddonUpdates")))
        self._menu_button.setChecked(bool(settings.get(menu_button.SETTING)))
        self._show_drag(gizmos.read())
        self._floating.setChecked(bool(settings.get("FloatingValues")))
        self._no_handles.setChecked(
            bool(settings.get("TreeEditHidesHandles")))
        self._snap.setChecked(bool(settings.get("SnapToFaces")))

    def saveSettings(self) -> None:  # noqa: N802
        for key, box in self._choices.items():
            settings.put(key, str(box.currentData()))
        settings.put("UnderConstrainedMarks", self._marks.isChecked())
        settings.put("RowToolTips", self._tips.isChecked())
        # FreeCAD's Selection page saves this too, first: write it only if
        # changed here, or this page's stale copy would undo that edit.
        if self._follow.isChecked() != self._followed:
            self._followed = self._follow.isChecked()
            settings.put("FollowSelection", self._followed)
        settings.put("EditOnDoubleClick", self._dbl.isChecked())
        settings.put("RepairProfiles", self._repair.isChecked())
        settings.put("AutoRename", self._rename.isChecked())
        settings.put("ToolStrip", self._tool_strip.isChecked())
        settings.put("AttachSketchByPoints", self._attach.isChecked())
        settings.put("DependencyArrows", self._arrows.isChecked())
        settings.put("HighlightRelated", self._related.isChecked())
        settings.put("DetailStrip", self._detail_strip.isChecked())
        settings.put("DetailAutoShow", self._auto_detail.isChecked())
        settings.put("InspectorInTasks", self._in_tasks.isChecked())
        settings.put("TreeLines", self._lines.isChecked())
        settings.put("Visible", self._visible.isChecked())
        settings.put("HeaderMaxPercent", self._percent.value())
        settings.put("HeaderMinWidth", self._min_width.value())
        settings.put("InspectorPinned", self._pinned.isChecked())
        settings.put("InspectorDocked", self._docked.isChecked())
        settings.put("CheckAddonUpdates", self._updates.isChecked())
        settings.put(menu_button.SETTING, self._menu_button.isChecked())
        settings.put("FloatingValues", self._floating.isChecked())
        settings.put("TreeEditHidesHandles", self._no_handles.isChecked())
        settings.put("SnapToFaces", self._snap.isChecked())
        gizmos.write({
            "plain": self._plain.currentData(),
            "key": self._key.currentData(),
            "coarse": self._coarse.isChecked(),
            "step": self._step.value(),
            "linear": self._linear.value(),
            "rotation": self._rotation.value(),
        })
        try:
            apply(set(QUICK) | _VIEW
                  | {menu_button.SETTING, "InspectorDocked",
                     "InspectorInTasks"})
        except Exception as exc:
            App.Console.PrintError("Nxt: could not apply preferences: %s\n"
                                   % exc)

    def _reset(self) -> None:
        """Put the page's fields back to Nxt's defaults; Apply or OK saves."""
        for key, box in self._choices.items():
            box.setCurrentIndex(max(0, box.findData(settings.DEFAULTS[key])))
        self._marks.setChecked(
            bool(settings.DEFAULTS["UnderConstrainedMarks"]))
        self._tips.setChecked(bool(settings.DEFAULTS["RowToolTips"]))
        self._follow.setChecked(bool(settings.DEFAULTS["FollowSelection"]))
        self._dbl.setChecked(bool(settings.DEFAULTS["EditOnDoubleClick"]))
        self._repair.setChecked(bool(settings.DEFAULTS["RepairProfiles"]))
        self._rename.setChecked(bool(settings.DEFAULTS["AutoRename"]))
        self._tool_strip.setChecked(bool(settings.DEFAULTS["ToolStrip"]))
        self._attach.setChecked(
            bool(settings.DEFAULTS["AttachSketchByPoints"]))
        self._arrows.setChecked(bool(settings.DEFAULTS["DependencyArrows"]))
        self._related.setChecked(
            bool(settings.DEFAULTS["HighlightRelated"]))
        self._detail_strip.setChecked(
            bool(settings.DEFAULTS["DetailStrip"]))
        self._auto_detail.setChecked(
            bool(settings.DEFAULTS["DetailAutoShow"]))
        self._in_tasks.setChecked(
            bool(settings.DEFAULTS["InspectorInTasks"]))
        self._lines.setChecked(bool(settings.DEFAULTS["TreeLines"]))
        self._visible.setChecked(bool(settings.DEFAULTS["Visible"]))
        self._percent.setValue(int(settings.DEFAULTS["HeaderMaxPercent"]))
        self._min_width.setValue(int(settings.DEFAULTS["HeaderMinWidth"]))
        self._pinned.setChecked(bool(settings.DEFAULTS["InspectorPinned"]))
        self._docked.setChecked(bool(settings.DEFAULTS["InspectorDocked"]))
        self._updates.setChecked(
            bool(settings.DEFAULTS["CheckAddonUpdates"]))
        self._menu_button.setChecked(
            bool(settings.DEFAULTS[menu_button.SETTING]))
        self._show_drag(gizmos.DEFAULTS)
        self._floating.setChecked(bool(settings.DEFAULTS["FloatingValues"]))
        self._no_handles.setChecked(
            bool(settings.DEFAULTS["TreeEditHidesHandles"]))
        self._snap.setChecked(bool(settings.DEFAULTS["SnapToFaces"]))

    def _show_drag(self, values: dict[str, Any]) -> None:
        self._plain.setCurrentIndex(
            max(0, self._plain.findData(values["plain"])))
        self._key.setCurrentIndex(max(0, self._key.findData(values["key"])))
        self._step.setValue(float(values["step"]))
        self._coarse.setChecked(bool(values["coarse"]))
        self._linear.setValue(int(values["linear"]))
        self._rotation.setValue(int(values["rotation"]))
        self._linear.setEnabled(bool(values["coarse"]))
        self._rotation.setEnabled(bool(values["coarse"]))
        self._update_note()

    def _update_note(self) -> None:
        size = self._step.value() * self._linear.value()
        self._linear_note.setText("= %s mm" % ("%g" % round(size, 3)))


# -- the Visualization page --

#: The ambient occlusion's ranges on the page.
INTENSITY_RANGE = (0.1, 3.0)
INTENSITY_STEP = 0.1
RADIUS_MAX = 100000.0
#: The automatic radius, in percent of the model's diagonal.
SPREAD_RANGE = (0.5, 25.0)
SPREAD_STEP = 0.5
EDGE_BLEND_RANGE = (0.0, 4.0)
EDGE_BLEND_STEP = 0.25
RESUME_RANGE = (0, 5000)
RESUME_STEP = 50


def _occlusion_labels() -> dict[str, dict[str, str]]:
    return {
        "AOQuality": {
            "low": translate("Nxt", "Low"),
            "medium": translate("Nxt", "Medium"),
            "high": translate("Nxt", "High"),
        },
        "AOWhileNavigating": {
            "keep": translate("Nxt", "Keep the effect"),
            "reduce": translate("Nxt", "Lower its quality"),
            "pause": translate("Nxt", "Pause the effect"),
        },
    }


class NxtVisualizationPage:
    """Edit > Preferences > FreeCAD-Nxt > Visualization."""

    def __init__(self) -> None:
        #: Set while the fields are filled: no live update then.
        self._loading = False
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(translate("Nxt", "Visualization"))
        self.form.setWindowIcon(QtGui.QIcon(str(resources.LOGO)))
        follow(self.form)
        outer = QtWidgets.QVBoxLayout(self.form)

        box = QtWidgets.QGroupBox(
            translate("Nxt", "Ambient occlusion"), self.form)
        layout = QtWidgets.QFormLayout(box)
        self._on = QtWidgets.QCheckBox(translate(
            "Nxt", "Shade creases and corners in the 3D view"), box)
        self._on.setToolTip(translate(
            "Nxt", "Darkens where surfaces meet, as ambient light does, "
                   "so shapes read at a glance."))
        layout.addRow(self._on)
        labels = _occlusion_labels()
        self._choices: dict[str, QtWidgets.QComboBox] = {}
        for key, text in (
                ("AOQuality", translate("Nxt", "Quality")),
                ("AOWhileNavigating", translate("Nxt", "While navigating"))):
            combo = QtWidgets.QComboBox(box)
            for value in CHOICES[key]:
                combo.addItem(labels[key][value], value)
            layout.addRow(text, combo)
            self._choices[key] = combo
        self._intensity = QtWidgets.QDoubleSpinBox(box)
        self._intensity.setRange(*INTENSITY_RANGE)
        self._intensity.setSingleStep(INTENSITY_STEP)
        self._intensity.setDecimals(1)
        layout.addRow(translate("Nxt", "Intensity"), self._intensity)
        self._radius = QtWidgets.QDoubleSpinBox(box)
        self._radius.setRange(0.0, RADIUS_MAX)
        self._radius.setSuffix(" mm")
        self._radius.setSpecialValueText(translate("Nxt", "Automatic"))
        self._radius.setToolTip(translate(
            "Nxt", "How far apart surfaces still shade each other.\n"
                   "Automatic follows the size of the model."))
        layout.addRow(translate("Nxt", "Radius"), self._radius)
        self._spread = QtWidgets.QDoubleSpinBox(box)
        self._spread.setRange(*SPREAD_RANGE)
        self._spread.setSingleStep(SPREAD_STEP)
        self._spread.setDecimals(1)
        self._spread.setSuffix(" %")
        self._spread.setToolTip(translate(
            "Nxt", "With an automatic radius: how far the shading spreads, "
                   "as a share of the model's size.\nThe same look on a "
                   "small part and on a building."))
        layout.addRow(translate("Nxt", "Spread"), self._spread)
        self._radius.valueChanged.connect(self._follow_radius)
        self._edge_blend = QtWidgets.QDoubleSpinBox(box)
        self._edge_blend.setRange(*EDGE_BLEND_RANGE)
        self._edge_blend.setSingleStep(EDGE_BLEND_STEP)
        self._edge_blend.setDecimals(2)
        self._edge_blend.setSuffix(" px")
        self._edge_blend.setToolTip(translate(
            "Nxt", "How softly the shading fades in beside edges and "
                   "vertices; 0 is a hard edge.\nApplied as you change "
                   "it."))
        layout.addRow(translate("Nxt", "Edge blend"), self._edge_blend)
        self._edge_blend.valueChanged.connect(self._live_edge_blend)
        self._resume = QtWidgets.QSpinBox(box)
        self._resume.setRange(*RESUME_RANGE)
        self._resume.setSingleStep(RESUME_STEP)
        self._resume.setSuffix(" ms")
        self._resume.setToolTip(translate(
            "Nxt", "How long the view stays still before the full "
                   "effect returns."))
        layout.addRow(translate("Nxt", "Back after"), self._resume)
        self._temporal = QtWidgets.QCheckBox(translate(
            "Nxt", "Refine over several frames"), box)
        self._temporal.setToolTip(translate(
            "Nxt", "Smoother shading, which keeps improving while the "
                   "view is still."))
        layout.addRow(self._temporal)
        from ..core import rawgl
        # shown only without QtOpenGL, where PyOpenGL is what helps
        self._needs = QtWidgets.QLabel(translate(
            "Nxt", "This needs the Python package PyOpenGL, which the "
                   "Addon Manager offers with Nxt."), box)
        self._needs.setWordWrap(True)
        missing = rawgl.missing() is not None
        self._needs.setVisible(missing)
        self._temporal.setEnabled(not missing)
        layout.addRow(self._needs)
        self._on.toggled.connect(self._follow_switch)
        outer.addWidget(box)
        outer.addWidget(self._troubleshooting())

        reset = QtWidgets.QPushButton(
            translate("Nxt", "Reset to defaults"), self.form)
        reset.clicked.connect(self._reset)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(reset)
        outer.addLayout(row)
        outer.addStretch(1)

    def _troubleshooting(self) -> QtWidgets.QGroupBox:
        """A switch for each part of the effect that could crash FreeCAD."""
        box = QtWidgets.QGroupBox(
            translate("Nxt", "Ambient occlusion troubleshooting"), self.form)
        layout = QtWidgets.QVBoxLayout(box)
        note = QtWidgets.QLabel(translate(
            "Nxt", "If FreeCAD crashes with ambient occlusion on, turn "
                   "these off one at a time, Refine over several frames "
                   "included, and report which one stops it."), box)
        note.setWordWrap(True)
        layout.addWidget(note)
        self._diagnostics: dict[str, QtWidgets.QCheckBox] = {}
        for key, text, tip in (
                ("AOInSketchEdit",
                 translate("Nxt", "Shade while a sketch is edited"),
                 translate("Nxt", "Off: the shading steps aside while a "
                                  "sketch is open for editing.")),
                ("AOLineMask",
                 translate("Nxt", "Keep edges and vertices unshaded"),
                 translate("Nxt", "Draws the model's lines into a mask of "
                                  "their own. Off: lines are shaded too.")),
                ("AOSharedContext",
                 translate("Nxt", "Share the 3D view's graphics cache"),
                 translate("Nxt", "Off: the shading's passes keep a cache "
                                  "of their own. Slower, and the shading "
                                  "may not show."))):
            check = QtWidgets.QCheckBox(text, box)
            check.setToolTip(tip)
            layout.addWidget(check)
            self._diagnostics[key] = check
        return box

    def _follow_switch(self, on: bool) -> None:
        for field in (*self._choices.values(), self._intensity,
                      self._radius, self._edge_blend, self._resume,
                      *self._diagnostics.values()):
            field.setEnabled(on)
        self._follow_radius()

    def _live_edge_blend(self, value: float) -> None:
        """Edge blend shows at once, for tuning while watching the view."""
        if self._loading:
            return
        settings.put("AOEdgeBlend", value)
        try:
            apply({"AOEdgeBlend"})
        except Exception:  # noqa: BLE001 - a Qt slot
            App.Console.PrintError("Nxt: could not apply the edge blend\n")

    def _follow_radius(self, *_args: object) -> None:
        """Spread counts only while the radius is automatic."""
        self._spread.setEnabled(self._on.isChecked()
                                and self._radius.value() == 0.0)

    def _show(self, value: Any) -> None:
        """Fill the fields from `value(key)`: the store or the defaults."""
        for key, combo in self._choices.items():
            combo.setCurrentIndex(max(0, combo.findData(value(key))))
        self._on.setChecked(bool(value("AmbientOcclusion")))
        self._intensity.setValue(float(value("AOIntensity")))
        self._radius.setValue(float(value("AORadius")))
        self._spread.setValue(float(value("AOSpread")))
        self._loading = True
        self._edge_blend.setValue(float(value("AOEdgeBlend")))
        self._loading = False
        self._resume.setValue(int(value("AOResumeDelay")))
        self._temporal.setChecked(bool(value("AOTemporal")))
        for key, check in self._diagnostics.items():
            check.setChecked(bool(value(key)))
        self._follow_switch(self._on.isChecked())

    # FreeCAD calls these two by name.
    def loadSettings(self) -> None:  # noqa: N802
        self._show(settings.get)

    def saveSettings(self) -> None:  # noqa: N802
        for key, combo in self._choices.items():
            settings.put(key, str(combo.currentData()))
        settings.put("AmbientOcclusion", self._on.isChecked())
        settings.put("AOIntensity", self._intensity.value())
        settings.put("AORadius", self._radius.value())
        settings.put("AOSpread", self._spread.value())
        settings.put("AOEdgeBlend", self._edge_blend.value())
        settings.put("AOResumeDelay", self._resume.value())
        settings.put("AOTemporal", self._temporal.isChecked())
        for key, check in self._diagnostics.items():
            settings.put(key, check.isChecked())
        try:
            apply(set(OCCLUSION))
        except Exception:  # noqa: BLE001 - called by FreeCAD's dialog
            App.Console.PrintError(
                "Nxt: could not apply the visualization preferences\n")

    def _reset(self) -> None:
        """Put the fields back to Nxt's defaults; Apply or OK saves."""
        self._show(settings.DEFAULTS.__getitem__)


#: The sketch page's switches, in order.
SKETCH_SWITCHES = ("SketchRelationOverlay", "SketchNxtStyle",
                   "SketchCapShown", "SketchCapHatched", "SketchCapOpaque",
                   "SketchModelMuted")
#: The sketch page's other fields.
SKETCH_RELATIONS = ("always", "contextual", "off")
PILL_SCALE_RANGE = (0.5, 3.0)
PILL_SCALE_STEP = 0.1
POINT_SIZE_RANGE = (1, 20)
#: The lightness field, in percent; its lowest value follows the theme.
BY_THEME = -1
PERCENT = 100


def _sketch_labels() -> dict[str, tuple[str, str]]:
    """(label, tooltip) of each sketch switch, translated now."""
    return {
        "SketchRelationOverlay": (
            translate("Nxt", "Nxt's constraint overlay in sketch edit"),
            translate("Nxt", "Dimensions and relations drawn by Nxt, over "
                             "the 3D view. Off: Sketcher's own drawing.")),
        "SketchNxtStyle": (
            translate("Nxt", "Nxt style for constraints"),
            translate("Nxt", "Dimension pills and relation glyphs; off, "
                             "the overlay shows Sketcher's style.")),
        "SketchCapShown": (
            translate("Nxt", "Cap the section cut"),
            translate("Nxt", "Fill where the sketch's plane cuts the "
                             "model.")),
        "SketchCapHatched": (
            translate("Nxt", "Hatch the cap"), ""),
        "SketchCapOpaque": (
            translate("Nxt", "Opaque cap"),
            translate("Nxt", "Hide the model behind the cap.")),
        "SketchModelMuted": (
            translate("Nxt", "Mute the other shapes"),
            translate("Nxt", "Draw the rest of the model in one grey, so "
                             "the sketch stands out.")),
    }


class NxtSketchPage:
    """Edit > Preferences > FreeCAD-Nxt > Sketch edit.

    What the sketch pill offers while a sketch is edited, kept here too.
    An open edit follows the display settings on its next redraw; the
    overlay and style switches, from the next edit.
    """

    def __init__(self) -> None:
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(translate("Nxt", "Sketch edit"))
        self.form.setWindowIcon(QtGui.QIcon(str(resources.LOGO)))
        follow(self.form)
        outer = QtWidgets.QVBoxLayout(self.form)
        box = QtWidgets.QGroupBox(translate("Nxt", "Sketch edit"),
                                  self.form)
        layout = QtWidgets.QFormLayout(box)
        self._switches: dict[str, QtWidgets.QCheckBox] = {}
        for key, (text, tip) in _sketch_labels().items():
            switch = QtWidgets.QCheckBox(text, box)
            switch.setToolTip(tip)
            layout.addRow(switch)
            self._switches[key] = switch
        self._relations = QtWidgets.QComboBox(box)
        for value, text in zip(SKETCH_RELATIONS, (
                translate("Nxt", "Always"),
                translate("Nxt", "For the selection"),
                translate("Nxt", "Off"))):
            self._relations.addItem(text, value)
        layout.addRow(translate("Nxt", "Relation glyphs"), self._relations)
        self._scale = QtWidgets.QDoubleSpinBox(box)
        self._scale.setRange(*PILL_SCALE_RANGE)
        self._scale.setSingleStep(PILL_SCALE_STEP)
        self._scale.setDecimals(1)
        self._scale.setSuffix(" \u00d7")
        layout.addRow(translate("Nxt", "Pill size"), self._scale)
        self._points = QtWidgets.QSpinBox(box)
        self._points.setRange(*POINT_SIZE_RANGE)
        self._points.setSuffix(" px")
        layout.addRow(translate("Nxt", "Point size"), self._points)
        self._lightness = QtWidgets.QSpinBox(box)
        self._lightness.setRange(BY_THEME, PERCENT)
        self._lightness.setSuffix(" %")
        self._lightness.setSpecialValueText(translate("Nxt", "By theme"))
        self._lightness.setToolTip(translate(
            "Nxt", "The muted shapes' grey. By theme: light on a light "
                   "theme, dark on a dark one."))
        layout.addRow(translate("Nxt", "Muted shapes' lightness"),
                      self._lightness)
        self._switches["SketchCapShown"].toggled.connect(self._follow_cap)
        self._switches["SketchModelMuted"].toggled.connect(
            self._lightness.setEnabled)
        outer.addWidget(box)
        reset = QtWidgets.QPushButton(
            translate("Nxt", "Reset to defaults"), self.form)
        reset.clicked.connect(self._reset)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(reset)
        outer.addLayout(row)
        outer.addStretch(1)

    def _reset(self) -> None:
        self._show(settings.DEFAULTS.__getitem__)

    def _follow_cap(self, shown: bool) -> None:
        for key in ("SketchCapHatched", "SketchCapOpaque"):
            self._switches[key].setEnabled(shown)

    def _show(self, value: Any) -> None:
        """Fill the fields from `value(key)`: the store or the defaults."""
        for key, switch in self._switches.items():
            switch.setChecked(bool(value(key)))
        self._relations.setCurrentIndex(
            max(0, self._relations.findData(str(value("SketchRelations")))))
        self._scale.setValue(float(value("SketchPillScale")))
        self._points.setValue(int(value("SketchPointSize")))
        grey = float(value("SketchModelLightness"))
        self._lightness.setValue(BY_THEME if grey < 0
                                 else round(grey * PERCENT))
        self._follow_cap(self._switches["SketchCapShown"].isChecked())
        self._lightness.setEnabled(
            self._switches["SketchModelMuted"].isChecked())

    # FreeCAD calls these two by name.
    def loadSettings(self) -> None:  # noqa: N802
        self._show(settings.get)

    def saveSettings(self) -> None:  # noqa: N802
        for key, switch in self._switches.items():
            settings.put(key, switch.isChecked())
        settings.put("SketchRelations", str(self._relations.currentData()))
        settings.put("SketchPillScale", self._scale.value())
        settings.put("SketchPointSize", self._points.value())
        percent = self._lightness.value()
        settings.put("SketchModelLightness",
                     -1.0 if percent == BY_THEME else percent / PERCENT)
