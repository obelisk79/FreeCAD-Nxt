import QtQuick

// The end of a row in a strip's Flow: it takes the rest of the line after
// the items before it, so what follows starts the next. Sized from what
// those items take up, never from positions, which the Flow sets from
// sizes and animates as items move.
// At least a pixel: a Flow skips items of no size. In edit mode it is a
// bar on a line of its own, a drop zone that starts a new row.
Item {
    id: lineEnd

    property bool across: true
    property bool editing: false
    property bool targeted: false
    property int size: 24
    //: Keeps its line-ending size in edit mode, only drawn as a hint: a
    //: bar on a line of its own would grow the strip (a row's end in a
    //: strip; the end zone after the last row does grow).
    property bool keepsSize: false
    //: How much of it shows in the strip's view (a line that keeps to its
    //: own end may run far past it).
    property real shown: rest
    //: Space at the end of its line it leaves free (a side strip's lock).
    property int reserve: 0
    //: The Flow it ends a line of, and what its line's items take up.
    property Item line: null
    property real used: 0
    readonly property int least: 1
    readonly property real rest: !line ? 0
        : (across ? line.width : line.height) - used

    //: In edit mode a bar across the whole strip, on a line of its own:
    //: all of it starts a new row.
    readonly property int bar: Math.round(size / 2)

    readonly property bool asBar: editing && !keepsSize

    //: Across its line: a row's end in edit mode is as deep as the row's
    //: items, to be dropped on; the line is that deep already. Not on a
    //: full row, where it may wrap onto a line of its own.
    readonly property int depth: asBar ? bar
        : (editing && keepsSize && rest > 2 * least ? size : least)

    width: across ? (asBar && line ? line.width : Math.max(least, rest))
                  : depth
    height: across ? depth
                   : (asBar && line ? line.height - reserve
                                    : Math.max(least, rest))

    // As a row's end in edit mode: a mark where the row ends, and the far
    // half lit while a drop there would start a new row.
    Rectangle {
        visible: lineEnd.editing && lineEnd.keepsSize
        x: 0
        y: 0
        width: lineEnd.across ? 2 : lineEnd.size
        height: lineEnd.across ? lineEnd.size : 2
        color: theme.border
    }

    Rectangle {
        visible: lineEnd.editing && lineEnd.keepsSize && lineEnd.targeted
        readonly property real seen: Math.max(0, Math.min(
            lineEnd.shown, lineEnd.across ? lineEnd.width : lineEnd.height))
        x: lineEnd.across ? seen / 2 : 0
        y: lineEnd.across ? 0 : seen / 2
        width: lineEnd.across ? seen / 2 : lineEnd.size
        height: lineEnd.across ? lineEnd.size : seen / 2
        radius: 4
        color: theme.pressed
        border.color: theme.accent
        border.width: 1
    }

    Rectangle {
        anchors.fill: parent
        visible: lineEnd.asBar
        radius: 4
        color: lineEnd.targeted ? theme.pressed : "transparent"
        border.color: lineEnd.targeted ? theme.accent : theme.border
        border.width: 1
        opacity: lineEnd.targeted ? 1 : 0.6
    }
}
