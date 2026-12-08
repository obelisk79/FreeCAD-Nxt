import QtQuick
import Nxt.Controls

// Nxt's command search on a strip: type, and the matches (every command
// FreeCAD has, and those of workbenches seen in earlier sessions) list
// under the field (toolbars/search.py). Up and Down pick, Enter runs,
// Escape clears. Context: `strip`, `area` and `theme`. In edit mode it is
// an item like any other, moved by the strip's hand.
Item {
    id: search

    property int size: 24
    property bool editing: false
    property bool across: true
    //: For drag ghosts, as a tool item's.
    readonly property string icon: ""
    readonly property string label: qsTr("Command search")

    width: across ? Math.round(size * 7) : size
    height: across ? size : Math.round(size * 1.2)

    function report() {
        const at = field.mapToItem(null, 0, field.height);
        strip.searchCommands(field.text, at.x, at.y, field.width, area);
    }

    TextField {
        id: field
        visible: search.across
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width
        placeholder: qsTr("Search commands")
        clearable: true
        enabled: !search.editing
        onTextChanged: search.report()
        onUpPressed: strip.searchStep(-1)
        onDownPressed: strip.searchStep(1)
        onAccepted: {
            if (strip.searchRun())
                field.text = "";
        }
        onDismissed: {
            if (field.text === "")
                field.input.focus = false;
            field.text = "";
        }
    }

    // A side strip has no room for a field: a button that opens one in a
    // popup beside the strip.
    Text {
        visible: !search.across
        anchors.centerIn: parent
        text: "\u2315"
        color: theme.text
        font.pixelSize: Math.round(search.size * 0.6)
    }

    TapHandler {
        enabled: !search.across && !search.editing
        onTapped: {
            const wide = search.size * 10;
            // beside the strip, on the side away from the window's edge
            const at = search.mapToItem(
                null, area === "right" ? -wide : search.width, 0);
            strip.openSearch(at.x, at.y, wide, area);
        }
    }

    // Closed as the field loses the keyboard; a turn later, so a click on
    // a result runs first.
    Timer {
        id: closing
        interval: 150
        onTriggered: strip.searchClose()
    }

    Connections {
        target: field.input
        function onActiveFocusChanged() {
            if (field.input.activeFocus)
                closing.stop();
            else
                closing.restart();
        }
    }

    NxtToolTip {
        shown: hover.hovered && !field.input.activeFocus
        text: search.editing ? search.label
                             : qsTr("Command search (Ctrl+Space): search every command, and run it")
    }
    HoverHandler { id: hover }
    Accessible.role: Accessible.EditableText
    Accessible.name: search.label
}
