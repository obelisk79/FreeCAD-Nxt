import QtQuick
import QtQuick.Controls.Basic

// Expression help under a value field once its text starts with "="
// (or, split, while the field is in expression mode).
// The field calls handleKey() first. A ToolTip window, since a popup
// window would grab the keyboard from the field.
Item {
    id: assist

    property Item input: null
    //: "Document#Name" or "Name".
    property string owner: ""
    //: The property the expression sets: its result is shown as it
    //: takes it (no unit for a plain number). "" shows it as is.
    property string path: ""
    //: The input holds only the expression; the field draws the "=".
    property bool split: false
    //: In split mode: the field is in expression mode.
    property bool expressing: false
    //: The host draws the list (ExpressionCard): no window of its own.
    property bool external: false
    //: The list is showing, in its window or in the host.
    readonly property bool listed: assist.external
        ? assist.typing && !assist.hushed && assist.suggestions.length > 0
        : popup.visible

    //: The expression with its "=", and the cursor in it.
    function whole() {
        return assist.split ? "=" + input.text : input.text;
    }
    function at() {
        return assist.split ? input.cursorPosition + 1 : input.cursorPosition;
    }

    readonly property bool available:
        typeof expressions !== "undefined" && assist.owner.length > 0
    readonly property bool typing: available && input !== null
                                   && input.activeFocus
                                   && (assist.split ? assist.expressing
                                       : input.text.trim().charAt(0) === "=")
    property var suggestions: []
    property int current: 0
    //: Set by the arrows. Return then takes it, even in a valid expression.
    property bool picked: false
    //: A name is being typed: its letters come right before the cursor.
    property bool naming: false
    //: Hidden by Escape until the text changes.
    property bool hushed: false
    property var result: ({ok: false, text: ""})
    //: The field lost the keyboard with the list open, perhaps to a press
    //: on it: it keeps what was typed until abandoned() says otherwise.
    readonly property bool holding: popup.visible
    //: The keyboard coming back to the field after a pick: not a new edit.
    property bool returning: false
    //: "=..." stopping part-way ("=", "=Sheet.", "=<<lab"): the field
    //: reverts it rather than set it.
    readonly property bool fragment: available && input !== null
                                     && (!assist.split || assist.expressing)
                                     && expressions.incomplete(assist.whole())
    //: A name half typed with suggestions for it: the result's error
    //: would only say it is half typed.
    readonly property bool quiet: assist.naming && !assist.result.ok
                                  && assist.suggestions.length > 0

    //: The keyboard left with the list open, and did not come back.
    signal abandoned()

    onExpressingChanged: assist.refresh()

    width: 0
    height: 0

    function refresh() {
        if (!assist.typing) {
            popup.close();
            return;
        }
        assist.suggestions = expressions.suggest(
            assist.owner, assist.whole(), assist.at());
        assist.current = 0;
        assist.picked = false;
        assist.naming = expressions.naming(assist.whole(), assist.at());
        // As it will be set: a card's lines joined into one.
        var joined = assist.whole().replace(/\s*\n\s*/g, " ");
        assist.result = assist.path.length > 0
            ? expressions.evaluateFor(assist.owner, assist.path, joined)
            : expressions.evaluate(assist.owner, joined);
        if (assist.hushed || assist.external) {
            popup.close();
            return;
        }
        var below = input.mapToItem(assist, 0, input.height + 2);
        var shift = expressions.anchorOffset(assist);
        // Wayland places popups against their parent item, not popup.x/y,
        // so the anchor item is moved (shifted by quick_host.window_offset).
        anchor.x = below.x + shift.x;
        anchor.y = below.y + shift.y;
        // Under the field, kept on the screen rather than in the view.
        var room = expressions.popupRoom(assist);
        if (room.width > 0) {
            var at = assist.mapToItem(null, anchor.x, anchor.y);
            var over = at.x + popup.width - (room.x + room.width);
            if (over > 0)
                anchor.x -= Math.min(over, at.x - room.x);
        }
        popup.open();
    }

    function accept(index) {
        var chosen = assist.suggestions[index];
        if (!chosen)
            return;
        var done = expressions.complete(assist.whole(), assist.at(),
                                        chosen.insert);
        var lead = assist.split ? /^\s*=\s*/.exec(done.text) : null;
        var cut = lead ? lead[0].length : 0;
        input.text = done.text.slice(cut);
        input.cursorPosition = Math.max(0, done.cursor - cut);
        if (!input.activeFocus && assist.external) {
            input.forceActiveFocus();
        } else if (!input.activeFocus) {
            assist.returning = true;
            returned.restart();
            input.forceActiveFocus();
            expressions.refocus(assist);
        }
    }

    function hush() {
        assist.hushed = true;
        popup.close();
    }

    // Return finishes the name being typed while the expression doesn't
    // evaluate yet, like FreeCAD's completer. Otherwise, as after an
    // operator or a space, the field gets Return and the list closes.
    function handleKey(event) {
        if (!assist.typing || !assist.listed)
            return false;
        var count = assist.suggestions.length;
        var enter = event.key === Qt.Key_Return || event.key === Qt.Key_Enter;
        if (event.key === Qt.Key_Escape) {
            assist.hush();
            return true;
        }
        if (count === 0) {
            if (enter)
                assist.hush();
            return false;
        }
        if (event.key === Qt.Key_Down) {
            assist.current = (assist.current + 1) % count;
            assist.picked = true;
            return true;
        }
        if (event.key === Qt.Key_Up) {
            assist.current = (assist.current + count - 1) % count;
            assist.picked = true;
            return true;
        }
        if (event.key === Qt.Key_Tab
                || (enter && (assist.picked
                             || (assist.naming && !assist.result.ok)))) {
            assist.accept(assist.current);
            return true;
        }
        if (enter)
            assist.hush();
        return false;
    }

    Connections {
        target: assist.input
        function onTextChanged() {
            assist.hushed = false;
            assist.refresh();
        }
        function onCursorPositionChanged() { assist.refresh(); }
        // A press on the suggestions can take the keyboard first (their
        // own window, on Windows): the list waits for the press to land.
        function onActiveFocusChanged() {
            if (!assist.input.activeFocus && popup.visible) {
                settle.restart();
                return;
            }
            settle.stop();
            assist.refresh();
        }
    }

    Timer {
        id: settle
        interval: 250
        onTriggered: {
            if (assist.input.activeFocus) {
                assist.refresh();
                return;
            }
            popup.close();
            assist.abandoned();
        }
    }
    Timer {
        id: returned
        interval: 300
        onTriggered: assist.returning = false
    }

    Item {
        id: anchor
        width: 1
        height: 1
    }

    ToolTip {
        id: popup
        parent: anchor
        x: 0
        y: 0
        popupType: Popup.Window
        focus: false
        closePolicy: Popup.NoAutoClose
        timeout: -1
        delay: 0
        enter: null
        exit: null
        // Placed by refresh(), not kept inside the view's window.
        margins: -1
        padding: 4
        width: Math.max(220, list.implicitWidth + 8)

        background: Rectangle {
            radius: 4
            color: theme.background
            border.width: 1
            border.color: theme.border
        }

        contentItem: Column {
            id: list
            spacing: 1

            Repeater {
                model: assist.suggestions

                Rectangle {
                    id: line
                    required property int index
                    required property var modelData
                    width: Math.max(212, row.implicitWidth + 12)
                    height: theme.fieldHeight
                    radius: 3
                    color: index === assist.current ? theme.accent
                         : lineHover.hovered ? theme.hover : "transparent"

                    Row {
                        id: row
                        x: 6
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 8

                        Text {
                            text: line.modelData.kind === "function" ? "ƒ"
                                : line.modelData.kind === "object" ? "◇"
                                : line.modelData.kind === "constant" ? "π"
                                : line.modelData.kind === "variable" ? "x"
                                : "·"
                            width: 10
                            font.pixelSize: theme.fontSmall
                            color: line.index === assist.current
                                   ? theme.accentText : theme.textDim
                        }
                        Text {
                            text: line.modelData.label
                            font.pixelSize: theme.fontSmall
                            color: line.index === assist.current
                                   ? theme.accentText : theme.text
                        }
                        Text {
                            visible: line.modelData.detail.length > 0
                            text: line.modelData.detail
                            font.pixelSize: theme.fontAside
                            color: line.index === assist.current
                                   ? theme.accentText : theme.textDim
                        }
                    }

                    HoverHandler { id: lineHover }
                    // On the press: a release may come after the list
                    // closed, once the field has lost the keyboard.
                    TapHandler {
                        onPressedChanged: if (pressed) assist.accept(line.index)
                    }
                }
            }

            Text {
                visible: assist.suggestions.length > 0
                leftPadding: 6
                text: qsTr("Tab to complete, ↑ ↓ to choose")
                font.pixelSize: theme.fontAside
                color: theme.textDim
            }
            Rectangle {
                width: parent.width
                height: 1
                visible: assist.suggestions.length > 0 && !assist.quiet
                color: theme.border
            }
            Text {
                visible: !assist.quiet
                width: Math.max(212, implicitWidth)
                leftPadding: 6
                topPadding: 2
                bottomPadding: 2
                text: assist.result.text.length === 0
                      ? qsTr("Type an expression")
                      : (assist.result.ok ? "= " + assist.result.text
                                          : assist.result.text)
                font.pixelSize: theme.fontSmall
                font.italic: !assist.result.ok
                color: assist.result.ok ? theme.text : theme.danger
                elide: Text.ElideRight
            }
        }
    }
}
