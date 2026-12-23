import QtQuick

// The editor for one property, chosen by the property's kind
// (spec.kind), with spec.editor picking a template's variant.
Item {
    id: editor

    property var spec: ({})
    //: The number field, for a ScrubLabel beside the editor.
    readonly property alias numberField: field
    property bool editable: true
    //: "Document#Name" for expression help; empty for none.
    property string owner: ""

    //: Names itself (a switch's text); off where a label column does.
    property bool labelled: true
    //: Links as removable chips and a + to pick more.
    property bool editsLinks: false
    property bool picking: false

    signal edited(var value)
    signal leadEdited(var value)
    signal linkRemoved(string key)
    signal linkOpened(string key)
    signal pickRequested()
    signal partEdited(string path, string text)
    //: [[path, text], ...]: components typed before one was entered.
    signal partsEdited(var parts)

    //: The component fields, in the spec's order.
    property var partFields: []
    //: What the field, or the components, last told: `settle` replaces it
    //: with the value it gave, and leaves alone what is being typed.
    property var sent: undefined
    property bool partsSent: false

    function send(text) {
        editor.sent = text;
        editor.edited(text);
    }

    function sendParts(entered: var): void {
        var parts = [];
        for (var i = 0; i < partFields.length; ++i) {
            var field = partFields[i];
            if (field === entered || (field.text !== field.shown
                                      && field.text !== field.rest))
                parts.push([field.path, field.text]);
        }
        editor.partsSent = true;
        if (parts.length === 1)
            partEdited(parts[0][0], parts[0][1]);
        else
            partsEdited(parts);
    }
    signal colourRequested()
    signal nativeRequested()

    readonly property string kind: editor.spec.kind || ""
    readonly property bool locked: !!editor.spec.readOnly
    readonly property var lead: editor.spec.lead || null
    readonly property bool hasExpression:
        !!editor.spec.expression && editor.spec.expression.length > 0
    //: What is edited: an expression as typed, else the value.
    readonly property string shown: editor.hasExpression
                                    ? "= " + editor.spec.expression
                                    : (editor.spec.text || "")
    //: What is read at rest: the value; the expression that sets it is
    //: in the tooltip, as it rarely fits beside it.
    readonly property string resting: editor.spec.mixed ? ""
                                      : (editor.spec.text || "")
    readonly property string worked: editor.resting
                                     + (editor.spec.unit
                                        ? " " + editor.spec.unit : "")
    readonly property bool editing: field.input.activeFocus

    //: Keeps what was typed as the keyboard leaves `field`.
    function leave(field) {
        if (field.assistFragment) {
            field.text = editor.spec.mixed ? "" : editor.shown;
            return;
        }
        if (field.text !== editor.shown
                && !(editor.spec.mixed && field.text === ""))
            editor.send(field.text);
    }

    //: After an edit: a click, or text sent, gives way to the value the
    //: object has now, which may not be the one asked for.
    function settle() {
        if (!later.running)
            forget.triggered();
        joined.settle();
        toggle.settle();
        editor.settleField();
        if (editor.partsSent) {
            editor.partsSent = false;
            for (var i = 0; i < partFields.length; ++i)
                partFields[i].settle();
        }
    }

    function settleField() {
        var stored = editor.spec.mixed ? "" : editor.shown;
        var focused = field.input.activeFocus;
        if (field.resting || (focused && field.text !== editor.sent))
            return;
        editor.sent = undefined;
        if (field.text === stored)
            return;
        field.text = stored;
        if (focused)
            Qt.callLater(editor.selectValue);
    }

    function escaped(text) {
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;")
                   .replace(/>/g, "&gt;");
    }
    //: A position's components; a rotation's follow them.
    readonly property int axes: 3
    readonly property bool isField: editor.kind === "quantity"
                                    || editor.kind === "number"
                                    || editor.kind === "text"
    property bool choosing: false
    //: The control whose list a press just closed: that press's click
    //: must not open it again.
    property var closedFrom: null

    // What a click chose, shown at once, before it is stored: the spec
    // comes back from the stored value a refresh later.
    //: Choices by property name.
    property var shownChoice: ({})
    //: A yes/no clicked, or undefined.
    property var shownCheck: undefined
    onSpecChanged: {
        shownChoice = ({});
        shownCheck = undefined;
    }

    function choiceOf(spec) {
        var name = spec ? spec.name || "" : "";
        return name in editor.shownChoice ? editor.shownChoice[name]
                                          : (spec && spec.text) || "";
    }

    //: Show `value` for `spec` now; tell `done` a frame later.
    function choose(spec, done, value) {
        var shown = Object.assign({}, editor.shownChoice);
        shown[spec.name || ""] = value;
        editor.shownChoice = shown;
        later.run(function () { done(value); });
    }

    // A frame after a click: its new look is drawn before the work it
    // sets off; and back to the stored look if that never lands.
    Timer {
        id: later
        property var work: null
        interval: 30
        function run(fn) { later.work = fn; later.restart(); forget.restart(); }
        onTriggered: if (later.work) later.work()
    }
    Timer {
        id: forget
        interval: 2500
        onTriggered: {
            editor.shownChoice = ({});
            editor.shownCheck = undefined;
        }
    }

    implicitWidth: body.implicitWidth
    implicitHeight: body.implicitHeight

    readonly property var leadingNumber: /^\s*[-+]?[\d.,]+(?:[eE][-+]?\d+)?/

    //: The wheel's step for a field of `unit`, as the drag handles step;
    //: null where nothing serves it.
    function wheelFor(unit) {
        if (editor.locked || typeof inspector === "undefined" || !inspector
                || !inspector.wheelStep)
            return null;
        return function (modifiers) {
            return inspector.wheelStep(unit || "", modifiers);
        };
    }

    function selectValue() {
        var input = field.input;
        if (!input.activeFocus)
            return;
        var number = editor.kind === "quantity" && !editor.hasExpression
                     ? editor.leadingNumber.exec(input.text) : null;
        if (number)
            input.select(number[0].search(/\S/), number[0].length);
        else
            input.selectAll();
    }

    Component {
        id: choices
        ChoiceList {}
    }

    //: A check box's click or Space: shown at once, told a frame later.
    function flipCheck() {
        var to = !(editor.shownCheck !== undefined
                   ? editor.shownCheck : !!editor.spec.checked);
        editor.shownCheck = to;
        later.run(function () { editor.edited(to); });
    }

    // The keyboard survives the cards being rebuilt: an edit that adds
    // or removes a card makes every field anew, the focused one too.
    readonly property bool remembers: typeof inspector !== "undefined"
                                      && !!inspector && !!editor.spec.name
    readonly property bool holdsFocus: {
        var item = editor.Window.activeFocusItem;
        while (item) {
            if (item === editor)
                return true;
            item = item.parent;
        }
        return false;
    }
    onHoldsFocusChanged: {
        if (!editor.remembers)
            return;
        if (editor.holdsFocus)
            inspector.focused = editor.spec.name;
        else if (inspector.focused === editor.spec.name)
            Qt.callLater(editor.takeFocusBack);     // a rebuild took it
    }
    Component.onCompleted: {
        if (editor.remembers && inspector.focused === editor.spec.name)
            Qt.callLater(editor.takeFocusBack);
    }

    //: Only when no field has the keyboard: the focused one went with
    //: the rebuild, and nothing else took it.
    function takeFocusBack() {
        if (!editor.visible || inspector.focused !== editor.spec.name)
            return;
        var now = editor.Window.activeFocusItem;
        if (now && now.activeFocusOnTab)
            return;                 // another control has it
        for (var item = now; item; item = item.parent) {
            if (item.remembers !== undefined)
                return;
        }
        var main = joined.visible ? joined
                 : editor.isField && !editor.locked ? field.input
                 : toggle.visible ? toggle
                 : dropBox.visible ? dropBox
                 : choice.visible ? choice
                 : checkBox.visible ? checkBox
                 : linkLead.visible ? linkLead : null;
        if (main)
            main.forceActiveFocus();
    }

    function labelOf(value, spec) {
        spec = spec || editor.spec;
        var values = spec.options || [];
        var labels = spec.optionLabels || [];
        var i = values.indexOf(value);
        return (i >= 0 && labels[i]) || value;
    }

    Timer {
        id: reopenGuard
        interval: Qt.styleHints.mouseDoubleClickInterval
        onTriggered: editor.closedFrom = null
    }

    function openChoices(anchor, spec, done) {
        if (editor.closedFrom === anchor)
            return;
        spec = spec || editor.spec;
        done = done || editor.edited;
        var root = anchor.Window.contentItem;
        // Back to the control the list was opened from, for the keyboard.
        var from = anchor.Window.activeFocusItem;
        // A view only as tall as its content (a task dialog's) cannot show
        // the list: its host offers a menu of its own instead.
        if (typeof nativeChoices !== "undefined" && nativeChoices) {
            var at = anchor.mapToItem(root, 0, anchor.height);
            var picked = nativeChoices.choose(
                spec.options, spec.optionLabels || [], spec.text || "",
                at.x, at.y, anchor.width);
            if (picked.length > 0 && picked !== editor.choiceOf(spec))
                editor.choose(spec, done, picked);
            if (from)
                from.forceActiveFocus();
            return;
        }
        var list = choices.createObject(root, {
            options: spec.options,
            labels: spec.optionLabels || [],
            current: spec.text,
            below: anchor.mapToItem(root, 0, anchor.height),
            anchorHeight: anchor.height,
            minWidth: anchor.width
        });
        editor.choosing = true;
        list.chosen.connect(function (value) {
            if (value !== editor.choiceOf(spec))
                editor.choose(spec, done, value);
        });
        list.pressedAway.connect(function () {
            editor.closedFrom = anchor;
            reopenGuard.restart();
        });
        list.Component.destruction.connect(function () {
            editor.choosing = false;
            if (from)
                from.forceActiveFocus();
        });
        list.forceActiveFocus();
    }

    Column {
        id: body
        width: editor.width
        spacing: 3

        Row {
            visible: editor.isField && !editor.locked
            spacing: 4
            width: parent.width
            height: theme.fieldHeight

            TextField {
                id: field
                owner: editor.kind === "text" ? "" : editor.owner
                title: editor.spec.label || ""
                path: editor.spec.name || ""
                bound: editor.hasExpression && !editor.spec.mixed
                readOnly: editor.locked
                width: parent.width
                leading: leadBox.visible ? leadBox.width : 0
                // The unit sits inside the field, after the number.
                suffix: !!editor.spec.unit && !editor.hasExpression
                        ? editor.spec.unit : ""
                // A value an expression sets: the value in the accent,
                // the expression after it; the field edits the expression.
                styled: editor.hasExpression && !editor.spec.mixed
                        ? "<font color=\"%1\">%2</font>"
                          .arg(theme.accent).arg(editor.escaped(editor.worked))
                        : ""
                placeholder: editor.spec.mixed ? qsTr("— mixed") : ""
                stepFor: (editor.kind === "quantity" || editor.kind === "number")
                         && !editor.spec.mixed
                         ? editor.wheelFor(editor.spec.unit) : null
                onStepped: editor.send(field.text)
                Component.onCompleted: field.text = editor.spec.mixed
                                                    ? "" : editor.shown
                HoverHandler { id: fieldHover }
                // The expression that sets the value, in full.
                NxtToolTip {
                    shown: fieldHover.hovered && editor.hasExpression
                           && !editor.spec.mixed && !editor.editing
                    text: "= " + editor.spec.expression
                }
                onAccepted: {
                    editor.leave(field);
                    field.input.focus = false;
                }
                onDismissed: {
                    field.text = editor.spec.mixed ? "" : editor.shown;
                    field.input.focus = false;
                }
                Connections {
                    target: editor
                    function onShownChanged() {
                        if (!field.input.activeFocus)
                            field.text = editor.spec.mixed ? ""
                                                           : editor.shown;
                    }
                }
                // What the value means (Type before Length), inside the field.
                DropBox {
                    id: leadBox
                    visible: !!editor.lead
                    inset: true
                    x: 1
                    y: 1
                    height: parent.height - 2
                    text: editor.lead ? editor.labelOf(editor.choiceOf(editor.lead),
                                                       editor.lead) : ""
                    onOpened: editor.openChoices(field, editor.lead, editor.leadEdited)
                }
                Connections {
                    target: field.input
                    // Deferred: the focusing press places the cursor later.
                    // Leaving the field keeps what was typed, as FreeCAD's
                    // own fields do: OK, or a click elsewhere, would lose
                    // an expression picked but not yet confirmed.
                    function onActiveFocusChanged() {
                        if (field.assistReturning)
                            return;
                        if (field.input.activeFocus)
                            Qt.callLater(editor.selectValue);
                        else if (!field.assistHolding)
                            editor.leave(field);
                    }
                }
                onAssistAbandoned: editor.leave(field)
            }

        }

        Row {
            visible: editor.kind === "bool" && !editor.spec.editor
            spacing: 5
            height: theme.fieldHeight

            Rectangle {
                id: checkBox
                anchors.verticalCenter: parent.verticalCenter
                width: theme.markSize
                height: theme.markSize
                radius: 2
                opacity: editor.locked ? 0.5 : 1.0
                activeFocusOnTab: !editor.locked
                Keys.onSpacePressed: editor.flipCheck()
                readonly property bool on: editor.shownCheck !== undefined
                                           ? editor.shownCheck
                                           : !!editor.spec.checked
                                             && !editor.spec.mixed
                color: on ? (checkTap.pressed ? Qt.darker(theme.accent, 1.15)
                                              : theme.accent)
                     : checkTap.pressed ? theme.pressed : "transparent"
                border.width: activeFocus ? 2 : 1
                border.color: on || checkHover.hovered || activeFocus
                              ? theme.accent : theme.border

                Text {
                    anchors.centerIn: parent
                    visible: parent.on || (!!editor.spec.mixed
                                           && editor.shownCheck === undefined)
                    text: editor.spec.mixed && editor.shownCheck === undefined
                          ? "–" : "✓"
                    font.pixelSize: theme.fontAside
                    color: editor.spec.mixed ? theme.textDim
                                             : theme.accentText
                }
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: editor.shownCheck !== undefined
                      ? (editor.shownCheck ? qsTr("on") : qsTr("off"))
                      : editor.spec.mixed ? qsTr("mixed")
                      : (editor.spec.checked ? qsTr("on") : qsTr("off"))
                font.pixelSize: theme.fontSmall
                font.italic: editor.locked
                color: editor.locked ? theme.textDim : theme.text
            }

            HoverHandler {
                id: checkHover
                enabled: !editor.locked
            }
            TapHandler {
                id: checkTap
                enabled: !editor.locked
                onTapped: editor.flipCheck()
            }
        }

        Segmented {
            id: joined
            visible: editor.spec.editor === "segmented"
                     && (editor.kind === "enum" || editor.kind === "bool")
            enabled: !editor.locked
            width: parent.width
            height: theme.fieldHeight
            value: editor.spec.mixed ? undefined
                 : editor.kind === "bool" ? !!editor.spec.checked
                 : editor.spec.text
            options: {
                var labels = editor.spec.optionLabels || [];
                if (editor.kind === "bool")
                    return [{value: false, label: labels[0] || qsTr("Off")},
                            {value: true, label: labels[1] || qsTr("On")}];
                var out = [];
                var values = editor.spec.options || [];
                for (var i = 0; i < values.length; ++i)
                    out.push({value: values[i], label: labels[i] || values[i]});
                return out;
            }
            onPicked: function (value) {
                if (value !== joined.value)
                    editor.edited(value);
            }
        }

        NxtSwitch {
            id: toggle
            visible: editor.kind === "bool" && editor.spec.editor === "switch"
            enabled: !editor.locked
            width: editor.labelled ? parent.width : implicitWidth
            height: theme.fieldHeight
            text: editor.labelled ? editor.spec.label || "" : ""
            stored: !!editor.spec.checked && !editor.spec.mixed
            onChangedTo: function (on) { editor.edited(on); }
        }

        DropBox {
            id: dropBox
            visible: !editor.labelled && editor.kind === "enum"
                     && editor.spec.editor !== "segmented" && !editor.locked
            width: parent.width
            text: editor.spec.mixed && !(editor.spec.name in editor.shownChoice)
                  ? qsTr("— mixed") : editor.labelOf(editor.choiceOf(editor.spec))
            active: editor.choosing
            onOpened: if (!editor.choosing) editor.openChoices(dropBox)
        }

        Chip {
            id: choice
            visible: editor.kind === "enum" && editor.spec.editor !== "segmented"
                     && !dropBox.visible
            text: (editor.spec.mixed && !(editor.spec.name in editor.shownChoice)
                   ? qsTr("— mixed") : editor.labelOf(editor.choiceOf(editor.spec)))
                  + (editor.locked ? "" : "  ▾")
            active: editor.choosing
            interactive: !editor.locked
            onClicked: if (!editor.choosing) editor.openChoices(choice)
        }

        Row {
            visible: editor.kind === "color"
            spacing: 6
            height: theme.fieldHeight

            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: theme.markSize + 2
                height: theme.markSize + 2
                radius: 2
                color: editor.spec.text || "transparent"
                border.width: 1
                border.color: colourHover.hovered ? theme.accent : theme.border
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: editor.spec.mixed ? qsTr("mixed") : (editor.spec.text || "")
                font.pixelSize: theme.fontSmall
                color: theme.text
            }
            HoverHandler {
                id: colourHover
                enabled: !editor.locked
            }
            TapHandler {
                enabled: !editor.locked
                onTapped: editor.colourRequested()
            }
        }

        Repeater {
            model: editor.kind === "placement" ? [qsTr("Position"), qsTr("Rotation")]
                 : editor.kind === "vector" ? [""] : []

            Column {
                id: line
                required property string modelData
                required property int index
                width: body.width
                spacing: 2

                Text {
                    visible: line.modelData.length > 0
                    text: line.modelData
                    font.pixelSize: theme.fontAside
                    color: theme.textDim
                }

                Flow {
                    width: parent.width
                    spacing: 4

                    Repeater {
                        model: {
                            var count = (editor.spec.parts || []).length;
                            if (editor.kind !== "placement")
                                return count;
                            return line.index === 0
                                ? Math.min(count, editor.axes)
                                : Math.max(0, count - editor.axes);
                        }

                        Row {
                            id: part
                            required property int index
                            readonly property var modelData:
                                (editor.spec.parts || [])[
                                    line.index * editor.axes + part.index]
                                || ({path: "", label: "", text: "", unit: ""})
                            spacing: 3
                            height: theme.fieldHeight

                            ScrubLabel {
                                anchors.verticalCenter: parent.verticalCenter
                                target: partField
                                text: part.modelData.label
                                font.pixelSize: theme.fontAside
                                font.bold: true
                                color: theme.textDim
                            }
                            TextField {
                                id: partField
                                owner: editor.owner
                                title: (editor.spec.label || "") + " "
                                       + part.modelData.label
                                bound: !!part.modelData.expression
                                readOnly: editor.locked
                                readonly property string path:
                                    part.modelData.path
                                //: Edited: the expression ("= ..."), if
                                //: one is bound, else the value.
                                readonly property string shown:
                                    partField.bound
                                    ? "= " + part.modelData.expression
                                    : part.modelData.text
                                //: Shown while not edited: the value.
                                readonly property string rest:
                                    part.modelData.text
                                function settle() {
                                    if (partField.resting)
                                        return;
                                    partField.text =
                                        partField.input.activeFocus
                                        ? partField.shown : partField.rest;
                                }
                                onShownChanged: partField.follow()
                                onRestChanged: partField.follow()
                                function follow() {
                                    if (!partField.input.activeFocus)
                                        partField.settle();
                                }
                                //: Room for a short number and, on hover,
                                //: the fx glyph and the steppers.
                                width: 72
                                Component.onCompleted: {
                                    partField.text = part.modelData.text;
                                    editor.partFields =
                                        editor.partFields.concat([partField]);
                                }
                                Component.onDestruction:
                                    editor.partFields = editor.partFields
                                        .filter(f => f !== partField)
                                stepFor: editor.wheelFor(part.modelData.unit)
                                onStepped: {
                                    editor.partsSent = true;
                                    editor.partEdited(part.modelData.path,
                                                      partField.text);
                                }
                                input.onActiveFocusChanged: {
                                    if (!partField.input.activeFocus)
                                        return;
                                    if (partField.bound)
                                        partField.text = partField.shown;
                                    Qt.callLater(partField.input.selectAll);
                                }
                                onAccepted: {
                                    editor.sendParts(partField);
                                    partField.input.focus = false;
                                }
                                onDismissed: {
                                    partField.text = part.modelData.text;
                                    partField.input.focus = false;
                                }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: part.modelData.unit.length > 0
                                text: part.modelData.unit
                                font.pixelSize: theme.fontAside
                                color: theme.textDim
                            }
                        }
                    }
                }
            }
        }

        // A link with a lead (Type before Up to face): the choice stays
        // on its line, so the type can be changed back.
        Row {
            visible: editor.kind === "link" && editor.editsLinks
            width: parent.width
            spacing: 4

            DropBox {
                id: linkLead
                objectName: "linkLead"
                visible: !!editor.lead
                text: editor.lead ? editor.labelOf(editor.choiceOf(editor.lead),
                                                   editor.lead) : ""
                onOpened: editor.openChoices(linkLead, editor.lead,
                                             editor.leadEdited)
            }
            LinkChips {
                width: parent.width - (linkLead.visible
                                       ? linkLead.width + parent.spacing : 0)
                items: editor.spec.chips || []
                editable: !editor.locked
                picking: editor.picking
                hint: editor.spec.pickHint || ""
                onRemoved: function (key) { editor.linkRemoved(key); }
                onOpened: function (key) { editor.linkOpened(key); }
                onPickRequested: editor.pickRequested()
            }
        }

        Flow {
            visible: editor.kind === "link" && !editor.editsLinks
            width: parent.width
            spacing: 3

            Repeater {
                model: editor.kind === "link" ? editor.spec.links : []
                Chip {
                    required property string modelData
                    text: modelData
                    interactive: false
                }
            }
            Text {
                visible: editor.kind === "link"
                         && (!editor.spec.links
                             || editor.spec.links.length === 0)
                text: qsTr("none")
                font.pixelSize: theme.fontSmall
                font.italic: true
                color: theme.textDim
            }
        }

        Row {
            visible: (editor.isField && editor.locked)
                     || editor.kind === "other"
                     || (editor.kind === "link" && !editor.locked
                         && !editor.editsLinks)
            spacing: 6
            width: parent.width

            Text {
                width: Math.min(implicitWidth,
                                parent.width - (edit.visible
                                                ? edit.width + 6 : 0))
                visible: editor.kind !== "link"
                text: editor.worked
                elide: Text.ElideRight
                font.pixelSize: theme.fontSmall
                font.italic: editor.locked
                color: theme.textDim
                Accessible.name: qsTr("%1, read only").arg(editor.spec.label || "")
                HoverHandler { id: lockedHover }
                NxtToolTip {
                    shown: lockedHover.hovered && editor.hasExpression
                    text: "= " + editor.spec.expression
                }
            }

            // FreeCAD's own editor, for unknown kinds and links.
            Text {
                id: edit
                visible: !editor.locked && (editor.kind === "other"
                                            || editor.kind === "link")
                text: qsTr("Edit…")
                font.pixelSize: theme.fontSmall
                font.underline: editHover.hovered
                color: theme.link
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Edit %1").arg(editor.spec.label || "")

                HoverHandler {
                    id: editHover
                }
                TapHandler { onTapped: editor.nativeRequested() }
            }
        }
    }
}
