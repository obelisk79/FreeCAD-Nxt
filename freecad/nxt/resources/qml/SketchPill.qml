import QtQuick
import Nxt.Controls
import Nxt.Tree

// Experimental: the sketch's solver status at the top centre of the 3D
// view (tools/sketch_panel.py), in place of the task panel's message.
// The link selects what the status is about; the gear opens the grid,
// snap and render order settings below the pill. Sized to its content.
Item {
    id: root

    property bool open: false
    readonly property var status: sketch.status
    readonly property var values: sketch.switches
    readonly property int gap: 6
    readonly property int pad: 10

    implicitWidth: Math.max(pill.width, root.open ? panel.width : 0)
    implicitHeight: pill.height + (root.open ? panel.height + gap : 0)

    // Every press on the pill or its settings stays here, gaps included.
    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.AllButtons
        onWheel: function (wheel) { wheel.accepted = true; }
    }

    function orderName(id) {
        return id === 1 ? qsTr("Normal")
             : id === 2 ? qsTr("Construction")
             : id === 3 ? qsTr("External") : "";
    }
    function paintUp(ctx, w, h, ink) {
        ctx.strokeStyle = ink;
        ctx.lineWidth = Math.max(1.2, w * 0.12);
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.beginPath();
        ctx.moveTo(w * 0.5, h * 0.85);
        ctx.lineTo(w * 0.5, h * 0.15);
        ctx.moveTo(w * 0.22, h * 0.43);
        ctx.lineTo(w * 0.5, h * 0.15);
        ctx.lineTo(w * 0.78, h * 0.43);
        ctx.stroke();
    }

    // A switch for one setting; absent where this FreeCAD lacks it.
    component Toggle: NxtSwitch {
        required property string key
        width: parent.width
        visible: root.values[key] !== undefined
        stored: root.values[key] === true
        onChangedTo: function (on) { sketch.turn(key, on); }
    }

    // A switch for one sketch edit display setting (Nxt's own).
    component DisplayToggle: NxtSwitch {
        required property string key
        width: parent.width
        stored: sketch.display[key] === true
        onChangedTo: function (on) { sketch.setDisplay(key, on); }
    }

    // A labelled slider for one display setting, dragged or clicked.
    component DisplaySlider: Item {
        id: slider

        required property string key
        property alias label: sliderCaption.text
        property real from: 0
        property real to: 1
        property real step: 0
        //: How the value reads beside the track.
        property var format: function (v) { return Math.round(v * 100) + "%"; }
        readonly property real value: sketch.display[key] === undefined
                                      ? from : sketch.display[key]
        readonly property real share: (value - from) / (to - from)

        function valueAt(x) {
            var v = from + Math.max(0, Math.min(1, x / track.width)) * (to - from);
            return step > 0 ? Math.round(v / step) * step : v;
        }

        width: parent.width
        height: theme.fieldHeight

        Text {
            id: sliderCaption
            anchors.verticalCenter: parent.verticalCenter
            font.pixelSize: theme.fontSmall
            color: theme.text
        }
        Text {
            id: reading
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: theme.fontSmall * 3
            horizontalAlignment: Text.AlignRight
            text: slider.format(slider.value)
            font.pixelSize: theme.fontSmall
            color: theme.textDim
        }
        Item {
            id: track
            anchors.right: reading.left
            anchors.rightMargin: root.gap
            anchors.verticalCenter: parent.verticalCenter
            width: Math.round(parent.width * 0.42)
            height: theme.fieldHeight

            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                height: 2
                radius: 1
                color: theme.border
            }
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width * slider.share
                height: 2
                radius: 1
                color: theme.accent
            }
            Rectangle {
                x: parent.width * slider.share - width / 2
                anchors.verticalCenter: parent.verticalCenter
                width: theme.fontSmall
                height: width
                radius: width / 2
                color: drag.pressed ? theme.accent : theme.text
            }
            MouseArea {
                id: drag
                anchors.fill: parent
                onPressed: function (mouse) { sketch.setDisplay(slider.key, slider.valueAt(mouse.x)); }
                onPositionChanged: function (mouse) {
                    if (pressed)
                        sketch.setDisplay(slider.key, slider.valueAt(mouse.x));
                }
            }
        }
    }

    // A labelled value: kept on Return or on leaving, dropped on Escape.
    component Value: Item {
        id: value

        property alias label: caption.text
        property string stored: ""
        //: Its number's unit, for the step ("mm", "°").
        property string unit: ""
        signal changedTo(string text)

        width: parent.width
        height: theme.fieldHeight

        // Dragged, it scrubs the value, as every number's label.
        ScrubLabel {
            id: caption
            target: field
            anchors.verticalCenter: parent.verticalCenter
            font.pixelSize: theme.fontSmall
            color: theme.text
        }
        TextField {
            id: field

            property bool typed: false

            function revert() {
                text = value.stored;
                typed = false;
            }
            function apply() {
                if (typed && text !== value.stored)
                    value.changedTo(text);
                typed = false;
            }

            anchors.right: parent.right
            width: Math.round(parent.width * 0.42)
            height: parent.height
            Component.onCompleted: revert()
            stepFor: stepsIn(value.unit)
            onEdited: if (input.activeFocus) typed = true
            onAccepted: apply()
            onStepped: {
                typed = true;
                apply();
            }
            onDismissed: {
                revert();
                input.focus = false;
            }
            input.onActiveFocusChanged: {
                if (!input.activeFocus)
                    apply();
            }
        }
        onStoredChanged: if (!field.typed) field.revert()
    }

    Rectangle {
        id: panel

        visible: root.open
        anchors.top: pill.bottom
        anchors.topMargin: root.gap
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.round(theme.rowHeight * 10)
        height: body.implicitHeight + 2 * root.pad
        radius: 6
        color: theme.surface
        border.width: 1
        border.color: theme.border

        Column {
            id: body
            x: root.pad
            y: root.pad
            width: parent.width - 2 * root.pad
            spacing: root.gap

            Toggle { key: "grid"; text: qsTr("Grid") }
            Toggle { key: "gridAuto"; text: qsTr("Grid auto-spacing") }
            Value {
                visible: root.values.spacing !== undefined
                label: qsTr("Spacing")
                unit: "mm"
                stored: root.values.spacing || ""
                onChangedTo: function (text) { sketch.setSpacing(text); }
            }
            Rectangle { width: parent.width; height: 1; color: theme.border }
            Toggle { key: "snap"; text: qsTr("Snap") }
            Toggle { key: "snapToGrid"; text: qsTr("Snap to grid") }
            Toggle { key: "snapToObjects"; text: qsTr("Snap to objects") }
            Value {
                label: qsTr("Snap angle")
                unit: "°"
                stored: root.values.snapAngle || ""
                onChangedTo: function (text) { sketch.setSnapAngle(text); }
            }
            Rectangle { width: parent.width; height: 1; color: theme.border }
            Toggle { key: "autoConstraints"; text: qsTr("Auto constraints") }
            Toggle { key: "autoRecompute"; text: qsTr("Auto-update") }
            Rectangle { width: parent.width; height: 1; color: theme.border }
            Text {
                text: qsTr("Display, experimental")
                font.pixelSize: theme.fontAside
                font.capitalization: Font.AllUppercase
                color: theme.textDim
            }
            DisplayToggle { key: "capShown"; text: qsTr("Cap the section cut") }
            DisplayToggle { key: "capHatched"; text: qsTr("Hatched cap") }
            DisplayToggle { key: "capOpaque"; text: qsTr("Opaque cap") }
            DisplayToggle { key: "modelMuted"; text: qsTr("Mute other shapes") }
            DisplaySlider {
                key: "modelLightness"
                label: qsTr("Shape lightness")
                visible: sketch.display.modelMuted === true
            }
            DisplaySlider {
                key: "pointSize"
                label: qsTr("Point size")
                from: 3
                to: 15
                step: 1
                format: function (v) { return Math.round(v) + " px"; }
            }
            Rectangle { width: parent.width; height: 1; color: theme.border }
            Text {
                text: qsTr("Render order, top first")
                font.pixelSize: theme.fontAside
                font.capitalization: Font.AllUppercase
                color: theme.textDim
            }
            Repeater {
                model: 3

                Item {
                    id: place

                    required property int index
                    readonly property var order: root.values.order || []

                    width: body.width
                    height: theme.rowHeight

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.orderName(place.order[place.index])
                        font.pixelSize: theme.fontSmall
                        color: theme.text
                    }
                    IconButton {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        visible: place.index > 0
                        paint: root.paintUp
                        tip: qsTr("Draw above")
                        onClicked: sketch.drawAbove(place.index)
                    }
                }
            }
        }
    }

    Rectangle {
        id: pill

        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        width: row.implicitWidth + 2 * root.pad
        height: Math.round(theme.rowHeight * 1.3)
        radius: height / 2
        color: theme.surface
        border.width: 1
        border.color: root.status.mark >= 3 ? theme.danger
                    : root.status.mark === 2 ? theme.warning : theme.border

        Row {
            id: row
            anchors.centerIn: parent
            spacing: root.gap

            SeverityMark {
                anchors.verticalCenter: parent.verticalCenter
                level: root.status.mark || 0
                size: theme.markSizeSmall
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: text.length > 0
                text: root.status.text || ""
                font.pixelSize: theme.fontSmall
                color: theme.text
            }
            // Built as IconButton is, which works over the 3D view: a
            // MouseArea (a TapHandler leaves the press to the view, which
            // starts a box selection), and the action a frame after the
            // release.
            Item {
                id: link
                anchors.verticalCenter: parent.verticalCenter
                visible: linkText.text.length > 0
                width: linkText.implicitWidth
                height: Math.max(linkText.implicitHeight, theme.rowHeight)
                Accessible.role: Accessible.Link
                Accessible.name: linkText.text

                Text {
                    id: linkText
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.status.link || ""
                    font.pixelSize: theme.fontSmall
                    font.underline: true
                    color: theme.link
                }
                // Degrees of freedom: what is free is selected and listed
                // in Contents; a problem's constraints are selected.
                // On the press: a pointer already moving on to the sketch
                // as the button comes up must not lose the click.
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onPressed: follow.restart()
                }
                Timer {
                    id: follow
                    interval: 30
                    onTriggered: {
                        if (root.status.action === "dof") {
                            sketch.contents.showFree();
                            sketch.selectFree();
                        } else {
                            sketch.select(root.status.action);
                        }
                    }
                }
            }
            IconButton {
                anchors.verticalCenter: parent.verticalCenter
                paint: Glyphs.gear
                iconScale: 0.7
                highlighted: root.open
                tip: root.open ? "" : qsTr("Sketch settings")
                name: qsTr("Sketch settings")
                onClicked: root.open = !root.open
            }
        }
    }
}
