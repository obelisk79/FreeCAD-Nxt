import QtQuick
import Nxt.Controls

// Edit mode's panel, over the top of the 3D view (toolbars/strip.py): the
// first row's lock and size, a zone that starts a new row on the top
// strip, the group editor and the drawer. It floats rather than sitting
// in the top strip, so opening it never resizes a docked toolbar: side
// strips would reflow their items, and keep that once it closed.
// Context: `strip` and `theme`. Drags leave this view through the
// bridge's carry (carryKey, carryTo), as between strips; an item carried
// here is removed from its strip, or, over the new-row zone, starts a new
// row on the top strip.
Item {
    id: panel

    readonly property int gap: Math.max(2, Math.round(theme.rowHeight * 0.15))
    readonly property int iconSize: strip.iconSize
    readonly property int itemSize: iconSize + 2 * Math.max(
        2, Math.round(iconSize * 0.2))
    readonly property bool locked: strip.lockedUnits.indexOf("first-row") >= 0
    //: A drag from the drawer, drawn here until it leaves this view.
    property bool dragging: false
    property point pointer
    property string dragIcon: ""
    property string dragText: ""
    //: Where a carried item is over this view; -1, -1 when it is not.
    property point carriedAt: Qt.point(-1, -1)
    readonly property bool carriedHere: carriedAt.x >= 0
    readonly property bool overNewRow: carriedHere && inNewRow(carriedAt)

    implicitHeight: content.implicitHeight + 2 * gap

    function inNewRow(point) {
        const at = newRow.mapFromItem(panel, point.x, point.y);
        return newRow.contains(at);
    }

    function focusSearch() { drawer.focusSearch() }

    Keys.onEscapePressed: strip.setEditing(false)

    Rectangle {
        anchors.fill: parent
        color: theme.background
        border.color: theme.border
        border.width: 1
    }

    // Removal: something carried here from a strip.
    Rectangle {
        anchors.fill: parent
        visible: panel.carriedHere && !panel.overNewRow && !panel.dragging
        color: "transparent"
        border.color: theme.danger
        border.width: 2
    }

    Column {
        id: content
        x: panel.gap
        y: panel.gap
        width: panel.width - 2 * panel.gap
        spacing: panel.gap

        Row {
            spacing: panel.gap * 2

            Row {
                spacing: panel.gap
                anchors.verticalCenter: parent.verticalCenter

                IconButton {
                    width: panel.itemSize
                    iconScale: 0.55
                    highlighted: panel.locked
                    tip: panel.locked
                         ? qsTr("Locked: the first row is the same in every workbench")
                         : qsTr("Lock: the first row the same in every workbench")
                    paint: panel.locked ? Glyphs.lock : Glyphs.unlock
                    onClicked: strip.setLocked("first-row", !panel.locked)
                }

                SizeStepper {
                    anchors.verticalCenter: parent.verticalCenter
                    label: qsTr("First row")
                    size: strip.iconSize
                    sizes: strip.iconSizes
                    onPicked: (size) => strip.setIconSize(size)
                }
            }

            // Workbenches whose commands the drawer and search do not know
            // yet: FreeCAD registers them only as each loads.
            Row {
                visible: strip.unindexed > 0 || strip.indexTotal > 0
                anchors.verticalCenter: parent.verticalCenter
                spacing: panel.gap

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: strip.indexTotal > 0
                          ? qsTr("Loading workbenches: %1 of %2").arg(
                                strip.indexProgress).arg(strip.indexTotal)
                          : qsTr("Workbenches not searched yet: %1").arg(
                                strip.unindexed)
                    color: theme.textDim
                    font.pixelSize: theme.fontSmall
                }

                TextButton {
                    id: indexButton
                    visible: strip.indexTotal === 0
                    anchors.verticalCenter: parent.verticalCenter
                    text: qsTr("Load them once")
                    onClicked: strip.indexWorkbenches()

                    NxtToolTip {
                        shown: indexButton.hovered
                        text: qsTr("Loads each workbench once, so the drawer and command search list all their commands, now and in later sessions")
                    }
                }
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Ctrl or Shift selects several; drag a separator to move what follows it")
                color: theme.textDim
                font.pixelSize: theme.fontSmall
            }
        }

        // Starts a new row at the end of the top strip.
        Rectangle {
            id: newRow
            objectName: "newRow"
            width: parent.width
            height: Math.round(panel.itemSize * 0.75)
            radius: 4
            color: panel.overNewRow ? theme.pressed : "transparent"
            border.color: panel.overNewRow ? theme.accent : theme.border
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: qsTr("Drop here to start a new row")
                color: theme.textDim
                font.pixelSize: theme.fontSmall
            }
        }

        GroupEditor {
            visible: strip.editedGroup >= 0
            width: parent.width
            itemSize: panel.itemSize
            iconSize: strip.iconSize
        }

        CommandDrawer {
            id: drawer
            width: parent.width
            itemSize: panel.itemSize
            iconSize: strip.iconSize
            onDragStarted: (key, tile, at) => {
                panel.dragging = true;
                panel.dragIcon = tile.icon || "";
                panel.dragText = tile.label || "";
                panel.pointer = tile.mapToItem(panel, at.x, at.y);
                strip.carryKey(key, panel.dragIcon, panel.dragText);
                strip.carryTo("panel", panel.pointer.x, panel.pointer.y);
            }
            onDragMoved: (tile, at) => {
                panel.pointer = tile.mapToItem(panel, at.x, at.y);
                strip.carryTo("panel", panel.pointer.x, panel.pointer.y);
            }
            onDragEnded: {
                panel.dragging = false;
                strip.carryEnd();
            }
        }
    }

    // The dragged drawer item, while the pointer is over this view.
    ToolItem {
        objectName: "dragGhost"
        visible: panel.dragging && panel.carriedHere
        enabled: false
        dimmed: false
        size: panel.itemSize
        iconSize: panel.iconSize
        icon: panel.dragIcon
        text: icon === "" ? panel.dragText : ""
        x: panel.pointer.x - width / 2
        y: panel.pointer.y - height / 2
        opacity: 0.9
    }

    // An item carried here from a strip, centred on the pointer.
    ToolItem {
        objectName: "dragGhost"
        visible: panel.carriedHere && !panel.dragging
        enabled: false
        dimmed: false
        size: panel.itemSize
        iconSize: panel.iconSize
        icon: strip.carriedIcon
        text: icon === "" ? strip.carriedText : ""
        x: panel.carriedAt.x - width / 2
        y: panel.carriedAt.y - height / 2
        opacity: 0.6
    }

    Connections {
        target: strip

        function onCarriedOver(target, x, y) {
            panel.carriedAt = target === "panel" ? Qt.point(x, y)
                                                 : Qt.point(-1, -1);
        }

        function onCarriedDropped(target, x, y) {
            panel.carriedAt = Qt.point(-1, -1);
            if (target !== "panel")
                return;
            if (panel.inNewRow(Qt.point(x, y)))
                strip.dropCarried("top", -1, -1);
            else
                strip.removeCarried();
        }

        function onEditingChanged() {
            if (strip.editing)
                panel.focusSearch();
        }
    }
}
