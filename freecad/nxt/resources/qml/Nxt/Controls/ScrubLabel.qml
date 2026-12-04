import QtQuick

// A number field's label: dragged sideways it scrubs the field, a step
// every few pixels; the value rests on release (TextField.scrubEnd). A
// click without a drag gives the field the keyboard. Plain text for a
// field that is not a number.
Text {
    id: label

    //: The TextField it names.
    property Item target: null
    readonly property bool scrubs: !!label.target && label.target.stepping

    //: Pixels of drag per step, and how far a press may wander first.
    readonly property real stepPixels: 4
    readonly property real dragStart: 3
    //: How far the hover highlight reaches past the text.
    readonly property real highlightPad: 3

    // Lit under the pointer, where dragging it scrubs.
    Rectangle {
        z: -1
        x: -label.highlightPad
        y: -label.highlightPad
        width: Math.min(label.contentWidth, label.width) + 2 * label.highlightPad
        height: label.height + 2 * label.highlightPad
        radius: 3
        color: drag.pressed ? theme.pressed : theme.hover
        visible: label.scrubs && (drag.containsMouse || drag.pressed)
    }

    MouseArea {
        id: drag
        anchors.fill: parent
        hoverEnabled: true
        enabled: label.scrubs
        cursorShape: Qt.SizeHorCursor
        preventStealing: true
        property real startX: 0
        property bool scrubbing: false

        onPressed: function (mouse) {
            startX = mouse.x;
            scrubbing = false;
        }
        onPositionChanged: function (mouse) {
            if (!pressed)
                return;         // hovering, for the highlight
            var moved = mouse.x - startX;
            if (!scrubbing) {
                if (Math.abs(moved) < label.dragStart)
                    return;
                scrubbing = true;
                label.target.scrubStart();
            }
            label.target.scrubTo(Math.round(moved / label.stepPixels),
                                mouse.modifiers);
        }
        onReleased: {
            if (scrubbing)
                label.target.scrubEnd();
            else
                label.target.input.forceActiveFocus();
            scrubbing = false;
        }
        onCanceled: {
            if (scrubbing)
                label.target.scrubEnd();
            scrubbing = false;
        }
    }
}
