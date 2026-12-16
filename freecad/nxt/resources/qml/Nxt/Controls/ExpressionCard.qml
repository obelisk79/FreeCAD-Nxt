import QtQuick
import QtQuick.Controls.Basic

// A larger editor for a field's expression, under the field and wider
// than its dock: references as chips, what each reads, the live result.
// It edits a copy; Apply (Return, or a click outside) puts it back in
// the field and commits it, Escape drops it. Made by TextField.openCard.
Item {
    id: card

    //: The TextField the expression belongs to.
    property Item field: null
    //: How it closes: "apply" (also a click outside), "cancel", "remove".
    property string outcome: "apply"
    //: What "remove" leaves in the field: the value the expression gave.
    property string removedValue: ""

    readonly property real widest: 560
    readonly property real narrowest: 320
    readonly property real gap: 2
    readonly property int linesShown: 3
    readonly property int suggestionsShown: 6
    readonly property int partsDelayMs: 150

    signal finished()

    width: 1
    height: 1

    //: Open with `body` (the expression after its "="), caret at `cursor`.
    function open(body, cursor) {
        editor.text = body;
        editor.cursorPosition = Math.min(cursor, editor.length);
        var below = card.field.mapToItem(card.parent, 0,
                                         card.field.height + card.gap);
        var shift = expressions.anchorOffset(card);
        card.x = below.x + shift.x;
        card.y = below.y + shift.y;
        var room = expressions.popupRoom(card);
        if (room.width > 0) {
            var at = card.mapToItem(null, 0, 0);
            var over = at.x + sheet.width - (room.x + room.width);
            if (over > 0)
                card.x -= Math.min(over, at.x - room.x);
        }
        sheet.open();
    }

    //: The expression as one line, for the field.
    function body() {
        return editor.text.replace(/\s*\n\s*/g, " ").trim();
    }

    function apply() {
        sheet.close();
    }

    function cancel() {
        card.outcome = "cancel";
        sheet.close();
    }

    //: The value the expression gives, in place of the expression.
    function remove() {
        if (!assist.result.ok)
            return;
        card.outcome = "remove";
        card.removedValue = assist.result.text;
        sheet.close();
    }

    Popup {
        id: sheet
        parent: card
        x: 0
        y: 0
        popupType: Popup.Window
        focus: true
        modal: false
        closePolicy: Popup.CloseOnPressOutside
        margins: -1
        padding: 12
        enter: null
        exit: null
        width: Math.max(card.narrowest,
                        Math.min(card.widest, card.field.width * 2))

        onOpened: editor.forceActiveFocus()
        onClosed: {
            var target = card.field;
            target.input.forceActiveFocus();
            if (card.outcome === "apply") {
                target.enterExpression(card.body());
                target.accepted();
            } else if (card.outcome === "remove") {
                target.leaveExpression(card.removedValue);
                target.accepted();
            } else {
                target.cardDismissed = true;
                Qt.callLater(target.caretToEnd);
            }
            card.finished();
        }

        background: Rectangle {
            radius: 6
            color: theme.background
            border.width: 1
            border.color: theme.border
        }

        contentItem: Column {
            spacing: 8

            Row {
                width: parent.width
                spacing: 8

                Text {
                    width: parent.width - outcome.width - parent.spacing
                    anchors.baseline: outcome.baseline
                    text: card.field.title
                    font.pixelSize: theme.fontSmall
                    font.bold: true
                    color: theme.text
                    elide: Text.ElideRight
                }
                Text {
                    id: outcome
                    width: Math.min(implicitWidth, sheet.availableWidth * 0.6)
                    elide: Text.ElideRight
                    text: assist.result.ok ? assist.result.text
                          : (assist.result.text.length > 0 && !assist.quiet
                             ? assist.result.text : " ")
                    font.pixelSize: assist.result.ok ? theme.fontSmall * 1.5
                                                     : theme.fontAside
                    font.bold: assist.result.ok
                    font.italic: !assist.result.ok
                    color: assist.result.ok ? theme.text : theme.danger
                }
            }

            Rectangle {
                width: parent.width
                height: Math.max(editor.contentHeight,
                                 editor.font.pixelSize * 1.6 * card.linesShown)
                        + 12
                radius: 4
                color: theme.overlay ? theme.chip : theme.background
                border.width: 1
                border.color: theme.accent

                Text {
                    id: lead
                    x: 6
                    y: 6
                    textFormat: Text.StyledText
                    text: "<i>f</i>x ="
                    font.pixelSize: theme.fontAside
                    color: theme.accent
                }

                TextEdit {
                    id: editor
                    objectName: "cardEditor"
                    x: lead.x + lead.width + 6
                    y: 6
                    width: parent.width - x - 6
                    wrapMode: TextEdit.Wrap
                    font.family: "monospace"
                    font.pixelSize: theme.fontSmall
                    color: theme.text
                    selectionColor: theme.accent
                    selectedTextColor: theme.accentText
                    selectByMouse: true
                    Component.onCompleted: expressions.highlight(
                        editor.textDocument, theme.accent)
                    onTextChanged: partsTimer.restart()

                    Keys.onPressed: function (event) {
                        if (assist.handleKey(event)) {
                            event.accepted = true;
                            return;
                        }
                        var enter = event.key === Qt.Key_Return
                                    || event.key === Qt.Key_Enter;
                        if (enter && !(event.modifiers & Qt.ShiftModifier)) {
                            card.apply();
                            event.accepted = true;
                        } else if (event.key === Qt.Key_Escape) {
                            card.cancel();
                            event.accepted = true;
                        }
                    }
                }
            }

            ExpressionAssist {
                id: assist
                objectName: "cardAssist"
                input: editor
                owner: card.field ? card.field.owner : ""
                path: card.field ? card.field.path : ""
                split: true
                expressing: true
                external: true
            }

            // Suggestions, here rather than in a window of their own.
            Column {
                width: parent.width
                visible: assist.listed
                spacing: 1

                Repeater {
                    model: assist.listed
                           ? assist.suggestions.slice(0, card.suggestionsShown)
                           : []

                    Rectangle {
                        id: line
                        required property int index
                        required property var modelData
                        width: parent.width
                        height: theme.fieldHeight
                        radius: 3
                        color: index === assist.current ? theme.accent
                             : lineHover.hovered ? theme.hover : "transparent"

                        Text {
                            x: 6
                            anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - detail.width - 18
                            elide: Text.ElideRight
                            text: line.modelData.label
                            font.pixelSize: theme.fontSmall
                            color: line.index === assist.current
                                   ? theme.accentText : theme.text
                        }
                        Text {
                            id: detail
                            anchors.right: parent.right
                            anchors.rightMargin: 6
                            anchors.verticalCenter: parent.verticalCenter
                            text: line.modelData.detail
                            font.pixelSize: theme.fontAside
                            color: line.index === assist.current
                                   ? theme.accentText : theme.textDim
                        }
                        HoverHandler { id: lineHover }
                        TapHandler {
                            onPressedChanged: if (pressed) assist.accept(line.index)
                        }
                    }
                }
            }

            // What each reference reads now.
            Flow {
                id: partsFlow
                width: parent.width
                spacing: 6
                visible: parts.count > 0
                property var found: []

                Timer {
                    id: partsTimer
                    interval: card.partsDelayMs
                    onTriggered: partsFlow.found = card.field
                        ? expressions.parts(card.field.owner, "=" + editor.text)
                        : []
                }

                Repeater {
                    id: parts
                    model: partsFlow.found

                    Rectangle {
                        id: part
                        required property var modelData
                        width: partColumn.width + 12
                        height: partColumn.height + 8
                        radius: 4
                        color: "transparent"
                        border.width: 1
                        border.color: theme.border

                        Column {
                            id: partColumn
                            x: 6
                            y: 4
                            Text {
                                width: Math.min(implicitWidth,
                                                partsFlow.width - 12)
                                elide: Text.ElideMiddle
                                text: part.modelData.text
                                font.pixelSize: theme.fontAside
                                color: theme.textDim
                            }
                            Text {
                                text: part.modelData.ok ? part.modelData.value : "?"
                                font.pixelSize: theme.fontSmall
                                color: part.modelData.ok ? theme.text : theme.danger
                            }
                        }
                    }
                }
            }

            Row {
                width: parent.width
                spacing: 8

                Text {
                    width: parent.width - buttons.width - parent.spacing
                    anchors.verticalCenter: parent.verticalCenter
                    wrapMode: Text.WordWrap
                    text: qsTr("Tab completes · Enter applies · Shift+Enter new line · Esc cancels")
                    font.pixelSize: theme.fontAside
                    color: theme.textDim
                }
                Row {
                    id: buttons
                    spacing: 6

                    TextButton {
                        visible: card.field.bound
                        enabled: assist.result.ok
                        opacity: enabled ? 1 : 0.5
                        danger: true
                        text: qsTr("Remove expression")
                        onClicked: card.remove()
                    }
                    TextButton {
                        primary: true
                        text: qsTr("Apply")
                        onClicked: card.apply()
                    }
                }
            }
        }
    }
}
