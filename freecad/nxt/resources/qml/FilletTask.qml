import QtQuick
import Nxt.Controls

// The Nxt fillet's and chamfer's task panel. `task` is tools/fillet_task.py's bridge;
// FreeCAD draws OK and Cancel above it.
Item {
    id: root

    readonly property int gap: 10
    readonly property color amber: theme.warning
    readonly property int nameWidth: 64
    readonly property int markSize: 10
    readonly property int rowFieldWidth: 72
    //: Varying with several edges: a row each, with its own start and end;
    //: with one or none, the Start and End above stand for them.
    readonly property bool listed: task.varying && task.edges.length > 1
    readonly property color amberWash: Qt.rgba(amber.r, amber.g, amber.b, 0.14)

    implicitWidth: 320
    implicitHeight: column.implicitHeight + 2 * gap

    Rectangle { anchors.fill: parent; color: theme.background }

    Column {
        id: column
        x: root.gap
        y: root.gap
        width: root.width - 2 * root.gap
        spacing: root.gap

        // -- size --
        Card {
            Row {
                visible: !task.varying
                width: parent.width
                // Dragged, it scrubs the radius, as every number's label.
                ScrubLabel {
                    width: parent.width / 2
                    target: radiusField
                    text: task.flat ? qsTr("Distance") : qsTr("Radius")
                    color: theme.textDim
                    font.pixelSize: theme.fontSmall
                }
                Text {
                    width: parent.width / 2
                    horizontalAlignment: Text.AlignRight
                    text: task.fits >= 0 ? qsTr("fits up to %1").arg(task.fitsText) : ""
                    color: root.amber
                    font.pixelSize: theme.fontSmall
                }
            }
            SizeField {
                id: radiusField
                objectName: "radiusField"
                visible: !task.varying
                width: parent.width
                current: task.radiusNumber
                expression: task.radiusExpression
                unit: task.radiusUnit
                submit: function (text) { return task.setRadiusText(text); }

                Rectangle {
                    anchors.fill: parent
                    radius: 3
                    color: "transparent"
                    border.width: 1
                    border.color: root.amber
                    visible: task.failing > 0
                }
            }
            Column {
                visible: task.varying && !root.listed
                width: parent.width
                spacing: 6
                SizeRow {
                    objectName: "startRow"
                    label: qsTr("Start")
                    current: task.startNumber
                    submit: function (text) { return task.setSizeText(true, text); }
                }
                SizeRow {
                    objectName: "endRow"
                    label: qsTr("End")
                    current: task.endNumber
                    submit: function (text) { return task.setSizeText(false, text); }
                }
            }
            // A row per edge, its own start and end.
            Column {
                width: parent.width
                spacing: 6
                visible: root.listed
                Repeater {
                    model: root.listed ? task.edges : []
                    delegate: Rectangle {
                        id: edgeRow
                        required property var modelData
                        required property int index
                        readonly property var size: task.sizes[index] || ({})
                        objectName: "edgeRow"
                        width: parent.width
                        height: Math.max(theme.fieldHeight, names.implicitHeight) + 8
                        radius: 6
                        color: modelData.short ? root.amberWash : theme.chip
                        border.width: 1
                        border.color: modelData.short ? root.amber : theme.border

                        HoverHandler {
                            onHoveredChanged: task.hover(hovered ? modelData.name : "")
                        }
                        Row {
                            x: 6
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 4
                            Rectangle {
                                objectName: "edgeMark"
                                width: root.markSize
                                height: root.markSize
                                radius: root.markSize / 2
                                color: edgeRow.modelData.colour
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            Column {
                                id: names
                                width: root.nameWidth
                                anchors.verticalCenter: parent.verticalCenter
                                Text {
                                    width: parent.width
                                    elide: Text.ElideRight
                                    text: edgeRow.modelData.name
                                    color: edgeRow.modelData.short ? root.amber : theme.text
                                    font.pixelSize: theme.fontSmall
                                }
                                Text {
                                    width: parent.width
                                    visible: edgeRow.modelData.short
                                    elide: Text.ElideRight
                                    text: edgeRow.modelData.limit
                                    color: root.amber
                                    font.pixelSize: theme.fontSmall - 1
                                }
                            }
                            SizeField {
                                objectName: "rowStart"
                                compact: true
                                width: root.rowFieldWidth
                                anchors.verticalCenter: parent.verticalCenter
                                current: edgeRow.size.start || ""
                                submit: function (text) {
                                    return task.setEdgeSize(edgeRow.index, true, text);
                                }
                            }
                            IconButton {
                                objectName: "swap"
                                anchors.verticalCenter: parent.verticalCenter
                                tip: qsTr("Swap start and end")
                                iconScale: 0.7
                                // Two arrows, one each way.
                                paint: function (ctx, w, h, ink) {
                                    ctx.strokeStyle = ink;
                                    ctx.lineWidth = Math.max(1.2, w / 9);
                                    ctx.lineCap = "round";
                                    ctx.lineJoin = "round";
                                    ctx.beginPath();
                                    ctx.moveTo(w * 0.1, h * 0.3);
                                    ctx.lineTo(w * 0.9, h * 0.3);
                                    ctx.moveTo(w * 0.7, h * 0.1);
                                    ctx.lineTo(w * 0.9, h * 0.3);
                                    ctx.lineTo(w * 0.7, h * 0.5);
                                    ctx.moveTo(w * 0.9, h * 0.7);
                                    ctx.lineTo(w * 0.1, h * 0.7);
                                    ctx.moveTo(w * 0.3, h * 0.5);
                                    ctx.lineTo(w * 0.1, h * 0.7);
                                    ctx.lineTo(w * 0.3, h * 0.9);
                                    ctx.stroke();
                                }
                                onClicked: task.swapEdge(edgeRow.index)
                            }
                            SizeField {
                                objectName: "rowEnd"
                                compact: true
                                width: root.rowFieldWidth
                                anchors.verticalCenter: parent.verticalCenter
                                current: edgeRow.size.end || ""
                                submit: function (text) {
                                    return task.setEdgeSize(edgeRow.index, false, text);
                                }
                            }
                            Text {
                                width: 14
                                anchors.verticalCenter: parent.verticalCenter
                                text: "×"
                                color: theme.textDim
                                font.pixelSize: theme.fontRow
                                horizontalAlignment: Text.AlignHCenter
                                MouseArea {
                                    anchors.fill: parent
                                    anchors.margins: -4
                                    onClicked: task.remove(edgeRow.modelData.name)
                                }
                            }
                        }
                    }
                }
            }

            Segmented {
                objectName: "variableSwitch"
                visible: task.canVary && !task.useAllEdges
                width: parent.width
                options: [{"value": "constant", "label": qsTr("Constant")},
                          {"value": "variable", "label": qsTr("Variable")}]
                value: task.variable ? "variable" : "constant"
                onPicked: function (value) { task.setVariable(value === "variable"); }
            }
        }

        // -- edges --
        Card {
            Row {
                width: parent.width
                spacing: 8
                Text {
                    width: parent.width - sourceLabel.width - clearButton.width - 16
                    text: task.useAllEdges ? qsTr("All edges · %1").arg(task.edges.length)
                                           : qsTr("Edges · %1").arg(task.edges.length)
                    color: theme.text
                    font.pixelSize: theme.fontRow
                    font.bold: true
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    id: sourceLabel
                    text: task.source
                    color: theme.textDim
                    font.pixelSize: theme.fontSmall
                    anchors.verticalCenter: parent.verticalCenter
                }
                PanelButton {
                    id: clearButton
                    text: qsTr("Clear")
                    enabled: task.edges.length > 0 && !task.useAllEdges
                    onClicked: task.clear()
                }
            }

            Flow {
                width: parent.width
                spacing: 6
                visible: !task.useAllEdges && !root.listed
                Repeater {
                    model: root.listed ? [] : task.edges
                    delegate: Rectangle {
                        required property var modelData
                        height: theme.chipHeight + 4
                        width: chipLabel.x + chipLabel.implicitWidth + remove.width + 6
                        radius: height / 2
                        color: modelData.short ? root.amberWash : theme.chip
                        border.width: 1
                        border.color: modelData.short ? root.amber : theme.border

                        HoverHandler {
                            onHoveredChanged: task.hover(hovered ? modelData.name : "")
                        }
                        Rectangle {
                            id: chipMark
                            objectName: "chipMark"
                            visible: task.varying
                            x: 8
                            width: root.markSize
                            height: root.markSize
                            radius: root.markSize / 2
                            color: modelData.colour
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            id: chipLabel
                            x: chipMark.visible ? chipMark.x + chipMark.width + 4 : 10
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData.short ? modelData.name + " · " + modelData.limit
                                                  : modelData.name
                            color: modelData.short ? root.amber : theme.text
                            font.pixelSize: theme.fontSmall
                        }
                        Text {
                            id: remove
                            anchors.right: parent.right
                            anchors.rightMargin: 6
                            anchors.verticalCenter: parent.verticalCenter
                            width: 14
                            text: "×"
                            color: theme.textDim
                            font.pixelSize: theme.fontRow
                            horizontalAlignment: Text.AlignHCenter
                            MouseArea {
                                anchors.fill: parent
                                anchors.margins: -4
                                onClicked: task.remove(modelData.name)
                            }
                        }
                    }
                }
            }

            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                text: task.useAllEdges
                      ? qsTr("Every edge of %1 is rounded.").arg(task.source)
                      : task.edges.length === 0
                        ? qsTr("Pick edges in the 3D view; a face adds all its edges.")
                        : root.listed ? qsTr("Pick again to remove. Hover a row to find its edge.")
                                     : qsTr("Pick again to remove. Hover a chip to find its edge.")
                color: theme.textDim
                font.pixelSize: theme.fontSmall
            }
        }

        // -- edges that do not fit --
        Notice {
            width: parent.width
            text: task.failing <= 0 ? ""
                  : task.varying
                    ? (task.flat ? qsTr("%1 of %2 edges won't chamfer at these sizes.")
                                 : qsTr("%1 of %2 edges won't fillet at these sizes."))
                        .arg(task.failing).arg(task.edges.length)
                    : (task.flat ? qsTr("%1 of %2 edges won't chamfer at %3.")
                                 : qsTr("%1 of %2 edges won't fillet at %3."))
                        .arg(task.failing).arg(task.edges.length).arg(task.radiusText)
            action: task.fits > 0 ? qsTr("Use %1 for all").arg(task.fitsText) : ""
            onActed: task.useFits()
        }

        // -- options --
        Card {
            Item {
                width: parent.width
                height: optionsTitle.implicitHeight
                Disclosure {
                    id: dart
                    anchors.verticalCenter: parent.verticalCenter
                    expanded: options.visible
                }
                Text {
                    id: optionsTitle
                    x: dart.width + 6
                    text: qsTr("Options")
                    color: theme.text
                    font.pixelSize: theme.fontRow
                    font.bold: true
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: options.visible = !options.visible
                }
            }
            Column {
                id: options
                width: parent.width
                spacing: 6
                visible: false
                NxtSwitch {
                    width: parent.width
                    text: qsTr("Use all edges")
                    stored: task.useAllEdges
                    onChangedTo: function (on) { task.setUseAllEdges(on) }
                }
                NxtSwitch {
                    width: parent.width
                    text: qsTr("Include tangent edges")
                    stored: task.tangentEdges
                    onChangedTo: function (on) { task.setTangentEdges(on) }
                }
                NxtSwitch {
                    width: parent.width
                    visible: !task.flat
                    text: qsTr("Curvature continuous (G2)")
                    stored: task.curvature
                    onChangedTo: function (on) { task.setCurvature(on) }
                }
                RatioField {
                    visible: !task.flat && task.curvature
                    label: qsTr("Tangent")
                    name: "TangentRatio"
                    value: task.tangentRatio
                }
                RatioField {
                    visible: !task.flat && task.curvature
                    label: qsTr("Curvature")
                    name: "CurvatureRatio"
                    value: task.curvatureRatio
                }
                NxtSwitch {
                    width: parent.width
                    visible: task.flat
                    text: qsTr("Triangular corners")
                    stored: task.triangleCorners
                    onChangedTo: function (on) { task.setTriangleCorners(on) }
                }
                NxtSwitch {
                    width: parent.width
                    text: qsTr("Show what changes")
                    stored: task.preview
                    onChangedTo: function (on) { task.setPreview(on) }
                }
                NxtSwitch {
                    width: parent.width
                    text: qsTr("Refine result")
                    stored: task.refine
                    onChangedTo: function (on) { task.setRefine(on) }
                }
            }
        }
    }

    // A number in the size's unit that applies as it is typed to rest:
    // Enter or leaving applies, Escape reverts, a refusal reverts.
    // `submit(text)` returns whether the text was taken. `expression`, when
    // set, is shown on focus. `compact` drops the unit and the steppers.
    component SizeField: TextField {
        id: size
        property string current
        property string expression: ""
        property string unit: ""
        property bool compact: false
        property var submit: null

        height: theme.fieldHeight
        suffix: bound || compact ? "" : unit
        owner: compact ? "" : task.owner
        bound: expression.length > 0
        stepFor: compact ? null : stepsIn(unit)
        Component.onCompleted: text = shown

        // Typed and not yet applied: kept over outside changes.
        property bool typed: false
        //: Edited: the expression ("= ..."), if one is bound.
        readonly property string shown: input.activeFocus && bound
            ? "= " + expression : current

        function revert() {
            text = shown
            typed = false
        }
        function apply() {
            if (typed && (assistFragment || !submit(text)))
                revert()
            typed = false
        }

        onShownChanged: if (!typed) text = shown
        onEdited: if (input.activeFocus) typed = text !== shown

        onAccepted: { apply(); input.selectAll() }
        onDismissed: { revert(); input.focus = false }
        onStepped: { typed = true; apply() }
        input.onActiveFocusChanged: {
            if (assistReturning)
                return
            if (input.activeFocus) {
                revert()
                Qt.callLater(input.selectAll)
            } else if (!assistHolding) {
                apply()
            }
        }
        onAssistAbandoned: apply()

        Connections {
            target: task
            function onChanged() {
                if (size.typed)
                    return
                size.revert()
                if (size.input.activeFocus)
                    size.input.selectAll()
            }
        }
    }

    // A labelled size field, the label scrubbing it.
    component SizeRow: Column {
        id: sizeRow
        property string label
        property alias current: field.current
        property alias submit: field.submit
        width: parent.width
        Row {
            width: parent.width
            ScrubLabel {
                width: parent.width / 2
                height: theme.fieldHeight
                verticalAlignment: Text.AlignVCenter
                target: field
                text: sizeRow.label
                color: theme.textDim
                font.pixelSize: theme.fontSmall
            }
            SizeField {
                id: field
                objectName: sizeRow.objectName + "Field"
                width: parent.width / 2
                unit: task.radiusUnit
            }
        }
    }

    // A rounded group of controls.
    component Card: Rectangle {
        default property alias content: inner.children
        width: column.width
        height: inner.implicitHeight + 24
        radius: 6
        color: theme.surface
        border.width: 1
        border.color: theme.border
        Column {
            id: inner
            x: 12; y: 12
            width: parent.width - 24
            spacing: 10
        }
    }

    // A G2 row of control points: how far along from the contact to the
    // corner, 0 to 1. Its label scrubs it.
    component RatioField: Row {
        id: ratio
        property string label
        property string name
        property string value
        width: parent.width
        spacing: 8
        ScrubLabel {
            width: (parent.width - parent.spacing) / 2
            anchors.verticalCenter: parent.verticalCenter
            target: field
            text: ratio.label
            color: theme.textDim
            font.pixelSize: theme.fontSmall
        }
        TextField {
            id: field
            width: (parent.width - parent.spacing) / 2
            height: theme.fieldHeight
            stepFor: function (modifiers) { return task.ratioStep }
            Component.onCompleted: text = ratio.value

            // Typed and not yet applied: kept over outside changes.
            property bool typed: false

            function apply() {
                if (typed && !task.setRatioText(ratio.name, text))
                    text = ratio.value
                typed = false
            }

            onEdited: if (input.activeFocus) typed = text !== ratio.value
            onAccepted: { apply(); input.selectAll() }
            onDismissed: { text = ratio.value; typed = false; input.focus = false }
            onStepped: { typed = true; apply() }
            // Previewed at once, quickly; worked out fully once it rests.
            onPreviewed: task.previewRatioText(ratio.name, text)
            input.onActiveFocusChanged: if (!input.activeFocus) apply()
        }
        onValueChanged: if (!field.typed) field.text = value
    }

    // A small outlined text button.
    component PanelButton: Rectangle {
        property alias text: label.text
        property color ink: theme.text
        signal clicked()
        height: theme.fieldHeight
        width: label.implicitWidth + 20
        radius: 4
        color: area.pressed && enabled ? theme.pressed
             : area.containsMouse && enabled ? theme.hover : "transparent"
        border.width: 1
        border.color: ink
        opacity: enabled ? 1.0 : 0.4
        Text {
            id: label
            anchors.centerIn: parent
            color: parent.ink
            font.pixelSize: theme.fontSmall
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            enabled: parent.enabled
            onClicked: parent.clicked()
        }
    }
}
