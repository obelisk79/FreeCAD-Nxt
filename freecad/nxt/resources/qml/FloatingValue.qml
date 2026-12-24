import QtQuick
import Nxt.Controls

// A value field in the 3D view beside a feature's drag arrow, bound to the
// task panel's own field through `field` (tools/float_input.py).
Rectangle {
    id: box

    //: The task field's text as last shown here. Other text was entered in
    //: this box; this text may be older than the field and is never sent.
    property string taken: ""
    Component.onCompleted: box.take()

    function take() {
        var whole = input.selectedText !== ""
                    && input.selectedText === input.text;
        box.taken = field.text;
        input.text = box.taken;
        if (whole)
            input.selectAll();
    }

    function send() {
        if (input.text !== box.taken && input.text !== field.text)
            field.commit(input.text);
        box.take();
    }

    function finish() {
        field.finish(input.text !== box.taken ? input.text : field.text);
        box.take();
        field.release();
    }

    // Handed over by float_input.py: Qt takes Tab for its focus chain first.
    function tab(backward) {
        input.tabOn(backward);
    }

    function takeKeyboard(selectAll) {
        field.grab();
        input.forceActiveFocus();
        if (selectAll)
            input.selectAll();
    }

    // Above the text, so a double click selects the whole value, not a word.
    MouseArea {
        anchors.fill: parent
        z: 1
        cursorShape: Qt.IBeamCursor
        onPressed: function (mouse) {
            box.takeKeyboard(false);
            input.cursorPosition = input.positionAt(
                mouse.x - input.x, input.height / 2);
        }
        onDoubleClicked: box.takeKeyboard(true)
    }

    // Only the text changes while the wheel turns; the value is set once it
    // rests, so the model is not recomputed on every notch.
    // Once the box has the keyboard, as every number field; before, the
    // wheel is the 3D view's.
    WheelHandler {
        id: wheel
        property real pending: 0
        property int steps: 0
        enabled: input.activeFocus
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: function (event) {
            box.turn(event.angleDelta.y,
                     (event.modifiers & Qt.ControlModifier) !== 0);
        }
    }
    // Called by float_input.py, which takes the wheel so the 3D view does not zoom.
    //: One wheel notch, in angleDelta units.
    readonly property int notch: 120

    function turn(angle, tenfold) {
        wheel.pending += angle / 120;
        var notches = wheel.pending > 0 ? Math.floor(wheel.pending)
                                        : Math.ceil(wheel.pending);
        if (notches === 0)
            return;
        wheel.pending -= notches;
        wheel.steps += notches * (tenfold ? 10 : 1);
        input.text = field.stepped(wheel.steps);
        wheelRest.restart();
    }
    Timer {
        id: wheelRest
        interval: 400
        onTriggered: {
            wheel.steps = 0;
            wheel.pending = 0;
            box.send();
        }
    }

    implicitWidth: Math.max(96, input.contentWidth + caption.width + 22)
    implicitHeight: theme.fieldHeight + 6
    radius: 4
    color: theme.background
    border.width: input.activeFocus ? 2 : 1
    border.color: input.activeFocus ? theme.accent : theme.border

    Text {
        id: caption
        anchors.left: parent.left
        anchors.leftMargin: 7
        anchors.verticalCenter: parent.verticalCenter
        text: field.label
        font.pixelSize: theme.fontAside
        color: theme.textDim
    }

    TextInput {
        id: input
        anchors.left: caption.right
        anchors.leftMargin: 6
        anchors.right: parent.right
        anchors.rightMargin: 7
        anchors.verticalCenter: parent.verticalCenter
        font.pixelSize: theme.fontRow
        color: theme.text
        clip: true
        horizontalAlignment: TextInput.AlignRight

        Connections {
            target: field
            function onTextChanged() {
                if (!input.activeFocus || input.text === box.taken)
                    box.take();
            }
            function onFocusRequested(selectAll) {
                box.takeKeyboard(selectAll);
            }
        }

        onActiveFocusChanged: {
            if (assist.returning)
                return;
            if (activeFocus)
                selectAll();
            else if (!assist.holding)
                box.send();
        }
        // The panel's formatting is shown back first, so focus loss finds nothing changed.
        // Up and Down step it, as every number field: a notch each.
        Keys.onUpPressed: function (event) {
            if (!assist.handleKey(event))
                box.turn(box.notch, (event.modifiers & Qt.ControlModifier) !== 0);
        }
        Keys.onDownPressed: function (event) {
            if (!assist.handleKey(event))
                box.turn(-box.notch, (event.modifiers & Qt.ControlModifier) !== 0);
        }
        Keys.onReturnPressed: function (event) {
            if (assist.handleKey(event))
                return;
            box.finish();
        }
        Keys.onEnterPressed: function (event) {
            if (assist.handleKey(event))
                return;
            box.finish();
        }
        function tabOn(backward) {
            box.send();
            field.tab(backward);
        }
        Keys.onTabPressed: tabOn(false)
        Keys.onBacktabPressed: tabOn(true)
        Keys.onEscapePressed: function (event) {
            if (assist.handleKey(event))
                return;
            box.take();
            field.release();
        }
        onTextEdited: field.preview(text)
        // Tab is not seen here: float_input.py takes it before QML.
        Keys.onPressed: function (event) {
            if (assist.handleKey(event))
                event.accepted = true;
        }
    }

    ExpressionAssist {
        id: assist
        input: input
        owner: field.owner
        onAbandoned: box.send()
    }

    Accessible.role: Accessible.EditableText
    Accessible.name: field.label
}
