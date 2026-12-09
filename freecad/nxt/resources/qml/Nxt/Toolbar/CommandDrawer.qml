import QtQuick
import Nxt.Controls

// The tool strip's drawer in edit mode: FreeCAD's commands, searched as
// typed (letters in order: "pdpad" finds Pad) and filtered by workbench.
// Double-click adds to the end of the strip; dragging places it. Context:
// `strip` and `theme`; the owner handles drags through `dragStarted`.
Item {
    id: drawer

    property int itemSize: 24
    property int iconSize: 16
    property int rows: 4
    readonly property int gap: Math.max(2, Math.round(theme.rowHeight * 0.15))
    readonly property int cellWidth: Math.round(theme.rowHeight * 8)
    readonly property real placedOpacity: 0.45
    //: The keys the separator and New group tiles drag as.
    readonly property string separatorKey: "|"
    readonly property string groupKey: "+group"
    readonly property string searchKey: "+search"

    //: (key, the tile under the pointer, the pointer in the tile)
    signal dragStarted(string key, Item tile, point grip)
    signal dragMoved(Item tile, point at)
    signal dragEnded()

    implicitHeight: header.height + gap + grid.height

    // A strip item dragged back here from another strip is removed.
    function focusSearch() { search.input.forceActiveFocus() }

    // One draggable tile: an icon and a name.
    component Tile: Rectangle {
        id: tile

        property string key: ""
        property string label: ""
        property string icon: ""
        property string tip: ""
        property bool placed: false
        property point pressedAt
        property bool dragging: false

        width: drawer.cellWidth - drawer.gap
        height: drawer.itemSize
        radius: 4
        color: hand.containsMouse && !placed ? theme.hover : "transparent"
        border.color: theme.border
        border.width: 1
        opacity: placed ? drawer.placedOpacity : 1

        Row {
            x: drawer.gap
            anchors.verticalCenter: parent.verticalCenter
            spacing: drawer.gap

            Image {
                visible: tile.icon !== ""
                width: drawer.iconSize
                height: drawer.iconSize
                sourceSize: Qt.size(drawer.iconSize * 2, drawer.iconSize * 2)
                source: tile.icon
                mipmap: true
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: tile.width - drawer.iconSize - 3 * drawer.gap
                text: tile.label
                elide: Text.ElideRight
                color: theme.text
                font.pixelSize: theme.fontSmall
            }
        }

        MouseArea {
            id: hand
            anchors.fill: parent
            hoverEnabled: true
            enabled: !tile.placed
            preventStealing: true
            cursorShape: tile.dragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            onPressed: (mouse) => tile.pressedAt = Qt.point(mouse.x, mouse.y)
            onPositionChanged: (mouse) => {
                if (!pressed)
                    return;
                if (!tile.dragging) {
                    if (Math.hypot(mouse.x - tile.pressedAt.x,
                                   mouse.y - tile.pressedAt.y)
                            < Qt.styleHints.startDragDistance)
                        return;
                    tile.dragging = true;
                    drawer.dragStarted(tile.key, tile, tile.pressedAt);
                }
                drawer.dragMoved(tile, Qt.point(mouse.x, mouse.y));
            }
            onReleased: {
                if (tile.dragging)
                    drawer.dragEnded();
                tile.dragging = false;
            }
            onCanceled: {
                if (tile.dragging)
                    drawer.dragEnded();
                tile.dragging = false;
            }
            onDoubleClicked: {
                if (tile.key === drawer.separatorKey)
                    strip.appendSeparator();
                else if (tile.key === drawer.groupKey)
                    strip.insertGroup(-1, "top");
                else
                    strip.appendCommand(tile.key);
            }
        }

        // By hover alone: a MouseArea's containsMouse could stay set when
        // its leave never came, and the tip stuck after a click.
        HoverHandler { id: tileHover }

        NxtToolTip {
            shown: tileHover.hovered && !hand.pressed && !tile.dragging
            text: tile.placed ? qsTr("Already on the toolbar")
                              : (tile.tip || tile.label)
        }
    }

    Row {
        id: header
        width: parent.width
        spacing: drawer.gap

        TextField {
            id: search
            width: drawer.cellWidth
            placeholder: qsTr("Search commands")
            clearable: true
            onDismissed: text === "" ? strip.setEditing(false) : text = ""
        }

        Tile {
            key: drawer.separatorKey
            label: qsTr("Separator")
            tip: qsTr("Drag a separator onto the toolbar")
            width: Math.round(drawer.cellWidth / 2)
            height: search.height
        }

        Tile {
            key: drawer.searchKey
            label: qsTr("Search Box")
            tip: qsTr("A 'Fuzzy' command search (Ctrl+Space)")
            width: Math.round(drawer.cellWidth / 2)
            height: search.height
        }

        Tile {
            key: drawer.groupKey
            label: qsTr("New group")
            tip: qsTr("Drag onto the toolbar, then drop commands on it")
            width: Math.round(drawer.cellWidth / 2)
            height: search.height
        }

        Flow {
            width: parent.width - search.width - drawer.cellWidth * 1.5
                   - editButtons.width - 4 * drawer.gap
            spacing: drawer.gap

            Repeater {
                model: strip.filters

                delegate: Rectangle {
                    id: chip
                    required property var modelData
                    readonly property bool chosen: strip.filter === modelData.id
                    width: chipLabel.implicitWidth + 2 * drawer.gap
                    height: theme.fieldHeight
                    radius: height / 2
                    color: chosen ? theme.pressed
                                  : chipHover.hovered ? theme.hover : "transparent"
                    border.color: chosen ? theme.accent : theme.border
                    border.width: 1

                    Text {
                        id: chipLabel
                        anchors.centerIn: parent
                        text: chip.modelData.label
                        color: theme.text
                        font.pixelSize: theme.fontSmall
                    }

                    HoverHandler { id: chipHover }
                    TapHandler { onTapped: strip.setFilter(chip.modelData.id) }
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: chip.modelData.label
                    Accessible.checked: chip.chosen
                }
            }
        }

        // The rows' icon sizes and the first row's lock, and leaving edit
        // mode.
        Row {
            id: editButtons
            spacing: drawer.gap

            // The top strip's first row: its label, its lock (the same in
            // every workbench) and its own icon size; then every other
            // row's.
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("First row")
                color: theme.textDim
                font.pixelSize: theme.fontSmall
            }

            IconButton {
                readonly property bool locked:
                    strip.lockedUnits.indexOf("first-row") >= 0
                anchors.verticalCenter: parent.verticalCenter
                width: drawer.itemSize
                iconScale: 0.55
                highlighted: locked
                tip: locked
                     ? qsTr("First row locked: it shows the same tools in every workbench. Click to let each workbench keep its own first row again.")
                     : qsTr("Lock the first row: show the same tools in it in every workbench, whichever is active. The other rows stay per workbench.")
                paint: locked ? Glyphs.lock : Glyphs.unlock
                onClicked: strip.setLocked("first-row", !locked)
            }

            SizeStepper {
                anchors.verticalCenter: parent.verticalCenter
                size: strip.iconSize
                sizes: strip.iconSizes
                onPicked: (size) => strip.setIconSize(size)
            }

            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 1
                height: Math.round(drawer.itemSize * 0.7)
                color: theme.border
            }

            SizeStepper {
                anchors.verticalCenter: parent.verticalCenter
                label: qsTr("Other icons")
                size: strip.otherIconSize
                sizes: strip.iconSizes
                onPicked: (size) => strip.setOtherIconSize(size)
            }

            TextButton {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Reset")
                onClicked: strip.resetLayout()
            }

            TextButton {
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Done")
                primary: true
                onClicked: strip.setEditing(false)
            }
        }
    }

    Connections {
        target: search.input
        function onTextChanged() { strip.setQuery(search.text) }
    }

    GridView {
        id: grid
        y: header.height + drawer.gap
        width: parent.width
        height: drawer.rows * cellHeight
        cellWidth: drawer.cellWidth
        cellHeight: drawer.itemSize + drawer.gap
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: strip.catalogModel

        delegate: Tile {
            required property var model
            key: model.key
            label: model.text
            icon: model.icon
            tip: model.tip
            placed: model.placed
        }

        Text {
            anchors.centerIn: parent
            visible: strip.loading || grid.count === 0
            text: strip.loading ? qsTr("Reading commands…")
                                : qsTr("No command matches")
            color: theme.textDim
            font.pixelSize: theme.fontSmall
        }
    }
}
