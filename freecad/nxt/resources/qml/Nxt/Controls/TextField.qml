import QtQuick

// A single-line text field, drawn by hand so the host's QtQuick.Controls
// style cannot reach it. Keys are surfaced as signals for the owner.
//
// Nxt's one number field: with `stepFor`, the wheel steps it once it has
// the keyboard (never on hover alone), Up/Down step it, steppers show on
// hover or focus, and a ScrubLabel naming it scrubs it. Each change rests
// before `stepped`: one recompute, one undo step. With an `owner` it takes
// "=" expressions, offered by an fx glyph; `bound` marks a value that one
// sets. An expression is a mode: a fixed "=" chip leads, the input holds
// only the expression, and `text` reads "=..." as before. Starting one
// ("=", fx), ⤢ or Shift+Enter edits it in an ExpressionCard, which has
// the suggestions; the field shows none of its own.
Item {
    id: field

    //: The field's text; "=..." while in expression mode.
    property string text: ""
    property alias input: input
    property string placeholder: ""
    //: Enables "=" expression help.
    property string owner: ""
    //: What the field sets, heading its expression card.
    property string title: ""
    //: The owner's property the field sets: results show as it takes them.
    property string path: ""
    //: Starting or editing an expression opens its card.
    property bool cardOnEdit: true
    //: The open expression card, or null.
    property Item card: null
    //: Its card was cancelled: a long expression stays in the field
    //: until the keyboard leaves.
    property bool cardDismissed: false
    readonly property bool overflowing: input.contentWidth > input.width
    //: A clear (x) button while there is text: for searches and filters.
    property bool clearable: false
    //: Shown after the text inside the field, not editable (a unit).
    property string suffix: ""
    //: Shown in place of the text while the field is not focused
    //: (StyledText); "" shows the text itself.
    property string styled: ""
    readonly property bool styledShown: field.styled.length > 0
                                        && !input.activeFocus
    readonly property alias styledTruncated: styledLabel.truncated
    //: Room kept at the start for something drawn over the field.
    property real leading: 0
    //: The step on the number, given the modifiers; null: not a number.
    property var stepFor: null
    //: The value comes from an expression: drawn in the accent, fx lit.
    property bool bound: false
    //: Read only: no steppers, no fx.
    property bool readOnly: false
    property real wheelPending: 0
    //: The text a scrub started from, and the steps so far.
    property string scrubBase: ""
    //: A bound value is the expression's: stepping it would replace it.
    readonly property bool stepping: field.stepFor !== null
                                     && !field.readOnly && !field.bound
                                     && !field.expressing
    readonly property bool steppersShown: field.stepping
        && (fieldHover.hovered || input.activeFocus)
    readonly property bool fxShown: field.owner.length > 0 && !field.readOnly
        && (field.bound || fieldHover.hovered || input.activeFocus)

    //: In expression mode: the input holds what follows the "=".
    property bool expressing: false
    //: The "=" as it was given ("= " from the inspector), kept so the
    //: text reads back as it came.
    property string expressionLead: "="
    property bool syncing: false
    readonly property var leadPattern: /^\s*=\s*/
    readonly property bool takesExpressions: field.owner.length > 0
                                             && !field.readOnly
    //: The whole expression is selected: the chip with it, so typing
    //: replaces the field, as it does a value.
    readonly property bool wholeSelected: field.expressing
        && input.text.length > 0 && input.selectionStart === 0
        && input.selectionEnd === input.text.length

    onTextChanged: if (!field.syncing) field.take(field.text)

    //: Shows `value`: "=..." enters expression mode.
    function take(value) {
        var lead = field.owner.length > 0 ? field.leadPattern.exec(value)
                                          : null;
        field.syncing = true;
        field.expressing = lead !== null;
        field.expressionLead = lead ? lead[0] : "=";
        input.text = lead ? value.slice(lead[0].length) : value;
        field.syncing = false;
        field.edited(field.text);
    }

    function joined() {
        return field.expressing ? field.expressionLead + input.text
                                : input.text;
    }

    function syncOut() {
        field.syncing = true;
        field.text = field.joined();
        field.syncing = false;
        field.edited(field.text);
    }

    //: Expression mode with `body` as the expression.
    function enterExpression(body) {
        field.syncing = true;
        field.expressing = true;
        field.expressionLead = "=";
        input.text = body;
        field.syncing = false;
        field.syncOut();
    }

    //: Back to a value: what was typed stays, without the "=".
    function leaveExpression(body) {
        field.syncing = true;
        field.expressing = false;
        input.text = body;
        field.syncing = false;
        input.cursorPosition = 0;
        field.syncOut();
    }

    //: The expression, in its card; a value starts an empty one.
    function openCard() {
        if (!field.takesExpressions || field.card !== null)
            return;
        // The card has its own list: the field's goes before the keyboard
        // leaves, or it would wait for it and then abandon the edit.
        assist.hush();
        if (!field.expressing)
            field.enterExpression("");
        var cursor = input.cursorPosition;
        var opened = cardComponent.createObject(field, {field: field});
        opened.finished.connect(function () {
            field.card = null;
            opened.destroy();
        });
        field.card = opened;
        opened.open(input.text, cursor);
    }

    function openIfEditing() {
        if (field.cardOnEdit && !field.cardDismissed && field.expressing
                && input.activeFocus)
            field.openCard();
    }

    function caretToEnd() {
        input.deselect();
        input.cursorPosition = input.text.length;
    }

    //: Keys the expression mode takes: Backspace at its start leaves it,
    //: and typing over the whole expression replaces the field.
    function expressionKey(event) {
        if (!field.expressing || field.readOnly)
            return false;
        var erase = event.key === Qt.Key_Backspace
                    || event.key === Qt.Key_Delete;
        var plain = !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier
                                         | Qt.MetaModifier));
        var typed = plain && event.text.length > 0
                    && event.text.charCodeAt(0) >= field.firstPrintable;
        if (field.wholeSelected && (erase || typed)) {
            field.leaveExpression(erase ? "" : event.text);
            field.caretToEnd();
            return true;
        }
        if (event.key === Qt.Key_Backspace && input.selectedText.length === 0
                && input.cursorPosition === 0) {
            field.leaveExpression(input.text);
            return true;
        }
        return false;
    }

    readonly property int firstPrintable: 32

    //: Stepped, and still to be told (`stepped`).
    readonly property bool resting: wheelRest.running

    signal edited(string value)
    //: The keyboard left while expression suggestions were open: commit
    //: then, not as it left (it may have gone to the list).
    signal assistAbandoned()
    //: The keyboard left for the suggestions or the card: not a leave.
    readonly property bool assistHolding: assist.holding || field.card !== null
    readonly property alias assistReturning: assist.returning
    readonly property alias assistFragment: assist.fragment
    signal accepted()
    signal dismissed()
    signal upPressed()
    signal downPressed()
    //: The wheel changed the number and came to rest.
    signal stepped()
    //: A step, scrub or wheel notch moved the number; it rests later
    //: (stepped). For a live preview.
    signal previewed()

    //: A stepFor for a number in `unit`, stepping as the drag handles do
    //: (numberSteps, given to every view); by one where there is none.
    function stepsIn(unit) {
        return function (modifiers) {
            return typeof numberSteps !== "undefined" && numberSteps
                ? numberSteps.wheelStep(unit || "", modifiers) : 1;
        };
    }

    //: One step up (1) or down (-1), as the steppers and Up/Down make it.
    function stepOnce(direction, modifiers) {
        if (field.stepping && field.step(direction * field.stepFor(modifiers)))
            wheelRest.restart();
    }

    function scrubStart() {
        field.scrubBase = input.text;
    }

    //: `steps` from where the scrub started; the value rests on release.
    function scrubTo(steps, modifiers) {
        if (!field.stepping)
            return;
        input.text = field.scrubBase;
        if (steps !== 0)
            field.step(steps * field.stepFor(modifiers));
    }

    function scrubEnd() {
        if (field.stepping && input.text !== field.scrubBase)
            field.stepped();
    }

    readonly property var numberAtStart:
        /^(\s*)([-+]?(?:\d+[.,]?\d*|[.,]\d+)(?:[eE][-+]?\d+)?)/

    function decimalsOf(text) {
        var match = /[.,](\d+)/.exec(text);
        return match ? match[1].length : 0;
    }

    //: The number at the start of the text moved by `delta`.
    function step(delta) {
        var match = field.numberAtStart.exec(input.text);
        if (!match)
            return false;
        var comma = match[2].indexOf(",") >= 0;
        var value = parseFloat(match[2].replace(",", ".")) + delta;
        var places = Math.max(field.decimalsOf(match[2]),
                              field.decimalsOf(String(Math.abs(delta))));
        var shown = value.toFixed(Math.min(places, 6));
        if (comma)
            shown = shown.replace(".", ",");
        input.text = match[1] + shown + input.text.slice(match[0].length);
        field.previewed();
        return true;
    }

    implicitHeight: theme.fieldHeight
    //: What a user puts inside the field (a lead choice) comes before its
    //: text: Tab goes in child order, so left to right.
    default property alias inside: front.data

    Rectangle {
        anchors.fill: parent
        radius: 3
        color: theme.overlay ? theme.chip : theme.background
        border.width: 1
        border.color: input.activeFocus ? theme.accent
                    : fieldHover.hovered ? theme.textDim
                    : theme.overlay ? theme.pillBorder
                    : theme.border
    }

    HoverHandler {
        id: fieldHover
        cursorShape: Qt.IBeamCursor
    }

    // Only the text changes while the wheel turns; the value is set once
    // it rests, so a spin is one recompute and one undo step.
    Timer {
        id: wheelRest
        interval: 400
        onTriggered: field.stepped()
    }

    // Only once the field has the keyboard: over a form, the wheel
    // scrolls the form (#265).
    WheelHandler {
        enabled: field.stepping && input.activeFocus
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: function (event) {
            field.wheelPending += event.angleDelta.y / 120;
            var notches = field.wheelPending > 0
                          ? Math.floor(field.wheelPending)
                          : Math.ceil(field.wheelPending);
            if (notches === 0)
                return;
            field.wheelPending -= notches;
            if (field.step(notches * field.stepFor(event.modifiers)))
                wheelRest.restart();
            input.selectAll();
        }
    }

    Text {
        anchors.verticalCenter: parent.verticalCenter
        x: 6 + field.leading
        visible: input.text.length === 0
        text: field.placeholder
        font.pixelSize: theme.fontSmall
        color: theme.textDim
        opacity: 0.8
    }

    Item {
        id: front
        anchors.fill: parent
    }

    TextInput {
        id: input
        anchors.fill: parent
        anchors.leftMargin: 6 + field.leading
                            + (chip.visible ? chip.width + field.chipGap : 0)
        anchors.rightMargin: field.trailing
                             + (suffixLabel.visible ? suffixLabel.width + 4
                                                    : 0)
                             + (outcome.visible ? outcome.width + 4 : 0)
        verticalAlignment: TextInput.AlignVCenter
        font.pixelSize: theme.fontSmall
        // At rest, a value an expression gives is in the accent.
        color: field.bound && !activeFocus ? theme.accent : theme.text
        opacity: field.styledShown ? 0 : 1
        selectionColor: theme.accent
        selectedTextColor: theme.accentText
        selectByMouse: true
        clip: true
        // Tab reaches every field, in reading order, as it does in
        // FreeCAD's own panels.
        activeFocusOnTab: !readOnly

        // "=" typed or pasted at the start enters expression mode.
        onTextChanged: {
            if (field.syncing)
                return;
            var lead = !field.expressing && field.takesExpressions
                       ? field.leadPattern.exec(text) : null;
            if (lead) {
                var cursor = Math.max(0, cursorPosition - lead[0].length);
                field.enterExpression(text.slice(lead[0].length));
                cursorPosition = Math.min(cursor, text.length);
                Qt.callLater(field.openIfEditing);
                return;
            }
            field.syncOut();
            if (field.expressing && field.card === null)
                Qt.callLater(field.openIfEditing);
        }

        Keys.onPressed: function (event) {
            if (field.expressionKey(event))
                event.accepted = true;
        }
        // Shift+Return: the expression in its card.
        Keys.onReturnPressed: function (event) {
            if ((event.modifiers & Qt.ShiftModifier) && field.takesExpressions)
                field.openCard();
            else
                field.accepted();
        }
        Keys.onEnterPressed: field.accepted()
        Keys.onEscapePressed: field.dismissed()
        Keys.onUpPressed: function (event) {
            if (field.stepping)
                field.stepOnce(1, event.modifiers);
            else
                field.upPressed();
        }
        Keys.onDownPressed: function (event) {
            if (field.stepping)
                field.stepOnce(-1, event.modifiers);
            else
                field.downPressed();
        }
    }

    Text {
        id: styledLabel
        visible: field.styledShown
        anchors.fill: input
        verticalAlignment: Text.AlignVCenter
        textFormat: Text.StyledText
        elide: Text.ElideRight
        text: field.styled
        font.pixelSize: theme.fontSmall
        color: theme.textDim
    }

    ExpressionAssist {
        id: assist
        input: input
        owner: field.owner
        path: field.path
        split: true
        expressing: field.expressing
        // The card lists suggestions; the field keeps only the result.
        external: true
        onAbandoned: field.assistAbandoned()
    }

    readonly property real chipGap: 3
    readonly property real chipPadding: 4

    // The "=" of an expression: not text, so it can't be overwritten.
    // A click selects the whole expression.
    Rectangle {
        id: chip
        visible: field.expressing && !field.styledShown
        x: 2 + field.leading
        anchors.verticalCenter: parent.verticalCenter
        height: parent.height - 2 * field.chipGap
        width: chipLabel.implicitWidth + 2 * field.chipPadding
        radius: 2
        color: field.wholeSelected ? theme.accent : theme.hover
        Text {
            id: chipLabel
            anchors.centerIn: parent
            textFormat: Text.StyledText
            text: "<i>f</i>x ="
            font.pixelSize: theme.fontAside
            color: field.wholeSelected ? theme.accentText : theme.accent
        }
        HoverHandler { cursorShape: Qt.ArrowCursor }
        TapHandler {
            onTapped: {
                input.forceActiveFocus();
                Qt.callLater(input.selectAll);
            }
        }
    }

    readonly property real outcomeShare: 0.4

    // What the expression gives, or a mark that it gives nothing yet;
    // the reason is in the suggestions.
    Text {
        id: outcome
        readonly property bool failed: !assist.result.ok
                                       && input.text.trim().length > 0
        visible: field.expressing && input.activeFocus && !assist.quiet
                 && assist.result.text.length > 0
                 && (assist.result.ok || outcome.failed)
        anchors.right: parent.right
        anchors.rightMargin: field.trailing
        anchors.verticalCenter: parent.verticalCenter
        width: Math.min(implicitWidth, field.width * field.outcomeShare)
        elide: Text.ElideRight
        text: assist.result.ok ? "→ " + assist.result.text : "!"
        font.pixelSize: theme.fontAside
        font.bold: !assist.result.ok
        color: assist.result.ok ? theme.textDim : theme.danger
    }

    //: Room the glyphs at the end take: clear, fx, steppers.
    readonly property real glyphSize: 14
    readonly property real trailing: 6
        + (clearButton.visible ? 14 : 0)
        + (expandButton.visible ? field.glyphSize : 0)
        + (fxButton.visible ? field.glyphSize : 0)
        + (steppers.visible ? field.glyphSize : 0)

    // The unit gives way to the glyphs, so a narrow field keeps room to
    // click into.
    Text {
        id: suffixLabel
        visible: field.suffix.length > 0 && !field.fxShown
                 && !field.steppersShown
        anchors.right: parent.right
        anchors.rightMargin: field.trailing
        anchors.verticalCenter: parent.verticalCenter
        text: field.suffix
        font.pixelSize: theme.fontSmall
        color: theme.textDim
    }

    Item {
        id: clearButton
        visible: field.clearable && input.text.length > 0
        width: 16
        height: 16
        anchors.right: parent.right
        anchors.rightMargin: 3
        anchors.verticalCenter: parent.verticalCenter

        Canvas {
            anchors.fill: parent
            antialiasing: true
            opacity: clearHover.hovered ? 1.0 : 0.55

            onPaint: {
                var ctx = getContext("2d");
                ctx.reset();
                var c = width / 2;
                var a = width * 0.22;
                ctx.strokeStyle = theme.textDim;
                ctx.lineWidth = 1.6;
                ctx.lineCap = "round";
                ctx.beginPath();
                ctx.moveTo(c - a, c - a);
                ctx.lineTo(c + a, c + a);
                ctx.moveTo(c + a, c - a);
                ctx.lineTo(c - a, c + a);
                ctx.stroke();
            }
        }

        HoverHandler { id: clearHover }
        TapHandler {
            onTapped: {
                input.text = "";
                field.dismissed();
            }
        }
    }

    // Expressions: "=" in the field, or this, enters expression mode; lit
    // while one is bound.
    Text {
        id: fxButton
        visible: field.fxShown
        width: field.glyphSize
        anchors.right: steppers.visible ? steppers.left : parent.right
        anchors.rightMargin: steppers.visible ? 0
                             : (clearButton.visible ? 18 : 3)
        anchors.verticalCenter: parent.verticalCenter
        horizontalAlignment: Text.AlignHCenter
        textFormat: Text.StyledText
        text: "<i>f</i>x"
        font.pixelSize: theme.fontSmall
        color: field.bound ? theme.accent
             : fxHover.hovered ? theme.text : theme.textDim
        HoverHandler { id: fxHover; cursorShape: Qt.PointingHandCursor }
        TapHandler {
            // After the focus handlers' own selection (Qt.callLater).
            onTapped: {
                input.forceActiveFocus();
                field.cardDismissed = false;
                field.openCard();
            }
        }
    }

    // The expression in a larger editor (ExpressionCard).
    Text {
        id: expandButton
        visible: field.expressing && !field.readOnly && field.fxShown
        width: field.glyphSize
        anchors.right: fxButton.left
        anchors.verticalCenter: parent.verticalCenter
        horizontalAlignment: Text.AlignHCenter
        text: "⤢"
        font.pixelSize: theme.fontSmall
        color: expandHover.hovered || field.overflowing ? theme.accent
                                                        : theme.textDim
        HoverHandler { id: expandHover; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: field.openCard() }
    }

    Component {
        id: cardComponent
        ExpressionCard {}
    }

    Connections {
        target: input
        function onActiveFocusChanged() {
            if (!input.activeFocus && field.card === null)
                field.cardDismissed = false;
        }
    }

    // Up and down a step, for a pointer without a wheel; held, it repeats.
    Column {
        id: steppers
        visible: field.steppersShown
        width: field.glyphSize
        anchors.right: parent.right
        anchors.rightMargin: 2
        anchors.verticalCenter: parent.verticalCenter

        Repeater {
            model: [1, -1]
            Item {
                id: arrow
                required property int modelData
                width: field.glyphSize
                height: (field.height - 4) / 2

                Rectangle {
                    anchors.fill: parent
                    radius: 2
                    color: press.pressed ? theme.pressed
                         : arrowHover.hovered ? theme.hover : "transparent"
                }
                Canvas {
                    anchors.fill: parent
                    antialiasing: true
                    readonly property bool lit: arrowHover.hovered
                    onLitChanged: requestPaint()
                    onPaint: {
                        var ctx = getContext("2d");
                        ctx.reset();
                        var c = width / 2, m = height / 2;
                        var a = Math.min(width, height) * 0.42;
                        ctx.fillStyle = lit ? theme.text : theme.textDim;
                        ctx.beginPath();
                        ctx.moveTo(c - a, m + arrow.modelData * a / 2);
                        ctx.lineTo(c + a, m + arrow.modelData * a / 2);
                        ctx.lineTo(c, m - arrow.modelData * a / 2);
                        ctx.closePath();
                        ctx.fill();
                    }
                }
                HoverHandler { id: arrowHover; cursorShape: Qt.ArrowCursor }
                MouseArea {
                    id: press
                    anchors.fill: parent
                    property int modifiers: 0
                    onPressed: function (mouse) {
                        modifiers = mouse.modifiers;
                        field.stepOnce(arrow.modelData, modifiers);
                        repeat.interval = field.repeatDelayMs;
                        repeat.start();
                    }
                    onReleased: repeat.stop()
                    onCanceled: repeat.stop()
                    Timer {
                        id: repeat
                        repeat: true
                        onTriggered: {
                            interval = field.repeatMs;
                            field.stepOnce(arrow.modelData, parent.modifiers);
                        }
                    }
                }
            }
        }
    }

    //: A held stepper: the wait before it repeats, then its pace.
    readonly property int repeatDelayMs: 400
    readonly property int repeatMs: 70
}
