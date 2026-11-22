import QtQuick
import Nxt.Controls
import Nxt.Inspector

// The Property Inspector: every property of the selection (inspector.py),
// in FreeCAD's groups on tinted cards; compact editors take half a row.
Rectangle {
    id: root
    implicitWidth: 330
    implicitHeight: 480

    //: Inside a task dialog: no filter or tabs, no background of its own.
    property bool bare: false
    //: The selection's name above the filter, where no frame shows it.
    property bool titled: false
    readonly property bool showTitle: titled && !bare
    //: The cards, whose height the task dialog sizes itself to.
    readonly property alias cards: groups
    //: Room the warning above the cards takes.
    readonly property real noticeHeight: alert.visible
                                         ? alert.height + root.gap : 0
    color: bare ? "transparent" : theme.background

    readonly property int pad: 8
    readonly property int gap: 8
    //: "Everything else", behind a template's cards: closed until asked
    //: for, or while filtering.
    property bool restOpened: false
    readonly property bool restShown: restOpened || filter.text.length > 0
    //: Names on the left, editors beside them, alike down every card:
    //: as wide as the longest name shown, within [64, 42% of the panel].
    readonly property real labelWidth: Math.max(64, Math.min(
        Math.round(width * 0.42), root.widestLabel + 10))
    readonly property real widestLabel: {
        var widest = 0;
        var cards = inspector.groups || [];
        for (var i = 0; i < cards.length; ++i) {
            var lists = [cards[i].items || [], cards[i].after || []];
            var columns = cards[i].columns || [];
            for (var c = 0; c < columns.length; ++c)
                lists.push(columns[c].items || []);
            for (var l = 0; l < lists.length; ++l)
                for (var j = 0; j < lists[l].length; ++j)
                    widest = Math.max(widest, labelMetrics.advanceWidth(
                                          lists[l][j].label || ""));
        }
        return Math.ceil(widest);
    }

    FontMetrics {
        id: labelMetrics
        font.pixelSize: theme.fontSmall
    }


    Item {
        id: heading
        x: root.pad
        y: root.pad
        width: root.width - 2 * root.pad
        visible: root.showTitle
        height: root.showTitle ? name.implicitHeight : 0

        Text {
            id: name
            width: parent.width
            text: inspector.title
            elide: Text.ElideRight
            font.pixelSize: theme.fontRow
            font.bold: true
            color: theme.text
        }
        HoverHandler { id: headingHover }
        NxtToolTip {
            shown: headingHover.hovered && name.truncated
            text: name.text
        }
    }

    Row {
        id: top
        x: root.pad
        y: root.pad + (root.showTitle ? heading.height + root.gap / 2 : 0)
        width: root.width - 2 * root.pad
        spacing: root.gap
        height: root.bare ? 0 : theme.fieldHeight
        visible: !root.bare

        TextField {
            id: filter
            width: parent.width - tabs.width - root.gap
            placeholder: qsTr("Filter")
            clearable: true
            onEdited: function (value) { inspector.setFilter(value); }
            onDismissed: {
                filter.text = "";
                inspector.setFilter("");
            }
        }

        Row {
            id: tabs
            spacing: 2

            Repeater {
                model: [{key: "Data", label: qsTr("Data")},
                        {key: "View", label: qsTr("View")}]

                Chip {
                    required property var modelData
                    text: modelData.label
                    active: inspector.tab === modelData.key
                    onClicked: inspector.setTab(modelData.key)
                }
            }
        }
    }


    // What is wrong with the object: its recompute failed, or a pick it
    // cannot take.
    Notice {
        id: alert
        anchors.top: top.bottom
        anchors.topMargin: root.bare ? 0 : root.gap
        x: root.pad
        width: root.width - 2 * root.pad
        text: inspector.notice || ""
    }

    ListView {
        id: groups
        anchors.top: alert.visible ? alert.bottom : top.bottom
        anchors.topMargin: root.bare && !alert.visible ? 0 : root.gap
        anchors.bottom: parent.bottom
        width: root.width
        clip: true
        spacing: root.gap
        boundsBehavior: Flickable.StopAtBounds
        model: inspector.groups
        // In a task dialog every card is made, so its height is known.
        cacheBuffer: root.bare ? 100000 : 320
        bottomMargin: root.pad

        delegate: Item {
            id: slot
            required property var modelData
            readonly property bool rest: !!modelData.rest
            readonly property bool tucked: !!modelData.behind && !root.restShown
            //: A MultiTransform's step: it can be dragged into another place.
            readonly property var step: modelData.step || null
            readonly property real dragged: stepDrag.active
                                            ? stepDrag.translation.y : 0

            z: stepDrag.active ? 2 : 0
            transform: Translate { y: slot.dragged }
            width: root.width
            height: slot.tucked ? (slot.rest ? restHeading.height + 4 : 0)
                                : group.y + group.height
            visible: height > 0

            // Behind a template's cards, the generic groups it left.
            Row {
                id: restHeading
                visible: slot.rest
                x: root.pad + 2
                y: 2
                spacing: 5
                Disclosure {
                    anchors.verticalCenter: parent.verticalCenter
                    expanded: root.restShown
                    onToggled: root.restOpened = !root.restOpened
                }
                Text {
                    text: qsTr("Everything else")
                    font.pixelSize: theme.fontAside
                    font.capitalization: Font.AllUppercase
                    font.letterSpacing: 0.6
                    font.underline: restHover.hovered
                    color: theme.textDim
                    HoverHandler {
                        id: restHover
                    }
                    TapHandler { onTapped: root.restOpened = !root.restOpened }
                }
                Text {
                    visible: !root.restShown
                    text: slot.modelData.restCount || ""
                    font.pixelSize: theme.fontAside
                    color: theme.textDim
                }
            }

        Rectangle {
            id: group
            readonly property var modelData: slot.modelData
            readonly property bool headed: modelData.heading !== false
            property bool opened: modelData.open || !headed

            visible: !slot.tucked
            x: root.pad
            y: slot.rest ? restHeading.height + 6 : 0
            width: root.width - 2 * root.pad
            height: groupBody.implicitHeight + 2 * root.pad
            radius: 4
            //: A strip of information (a pattern's instance count).
            readonly property bool banner: !!modelData.banner
            color: banner ? Qt.tint(theme.surface,
                                    Qt.rgba(theme.accent.r, theme.accent.g,
                                            theme.accent.b, 0.18))
                          : theme.surface
            // A step stands apart from the next: framed, lit while open.
            border.width: slot.step || stepDrag.active || banner ? 1 : 0
            border.color: stepDrag.active || banner
                          || (slot.step && group.opened)
                          ? theme.accent : theme.border

            Column {
                id: groupBody
                x: root.pad
                y: root.pad
                width: parent.width - 2 * root.pad
                spacing: root.gap

                Row {
                    visible: group.headed
                    spacing: 5
                    width: parent.width

                    // Drag a step into another place in the order.
                    Text {
                        id: grip
                        visible: !!slot.step
                        anchors.verticalCenter: parent.verticalCenter
                        text: "⋮⋮"
                        font.pixelSize: theme.fontSmall
                        color: gripHover.hovered || stepDrag.active
                               ? theme.text : theme.textDim
                        HoverHandler {
                            id: gripHover
                            cursorShape: Qt.SizeVerCursor
                        }
                        DragHandler {
                            id: stepDrag
                            target: null
                            xAxis.enabled: false
                            onActiveChanged: if (!active) root.dropStep(slot)
                        }
                        NxtToolTip {
                            shown: gripHover.hovered && !stepDrag.active
                            text: qsTr("Drag to reorder")
                        }
                    }
                    // The step's place in the order.
                    Rectangle {
                        visible: !!slot.step
                        anchors.verticalCenter: parent.verticalCenter
                        width: theme.fieldHeight - 6
                        height: width
                        radius: width / 2
                        color: group.opened ? theme.accent : theme.chip
                        Text {
                            anchors.centerIn: parent
                            text: group.modelData.number || ""
                            font.pixelSize: theme.fontAside
                            font.bold: true
                            color: group.opened ? theme.accentText
                                                : theme.text
                        }
                    }
                    Disclosure {
                        anchors.verticalCenter: parent.verticalCenter
                        expanded: group.opened
                        onToggled: {
                            group.opened = !group.opened;
                            inspector.setGroupOpen(group.modelData.name,
                                              group.opened);
                        }
                    }
                    Text {
                        text: group.modelData.title || group.modelData.name
                        font.pixelSize: theme.fontSmall
                        font.bold: true
                        font.underline: titleHover.hovered
                        color: theme.text
                        HoverHandler {
                            id: titleHover
                        }
                        TapHandler {
                            onTapped: {
                                group.opened = !group.opened;
                                inspector.setGroupOpen(group.modelData.name,
                                                  group.opened);
                            }
                        }
                    }
                    Text {
                        visible: !group.opened
                        width: parent.width - x - (stepButtons.visible
                                                   ? stepButtons.width + 5 : 0)
                        horizontalAlignment: group.modelData.summary
                                             ? Text.AlignRight : Text.AlignLeft
                        elide: Text.ElideRight
                        text: group.modelData.summary
                              || group.modelData.count
                              || group.modelData.items.length
                        font.pixelSize: theme.fontSmall
                        color: theme.textDim
                    }
                    Item {
                        visible: !!slot.step && group.opened
                        width: parent.width - x - stepButtons.width
                        height: 1
                    }
                    Row {
                        id: stepButtons
                        visible: !!slot.step
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        StepButton {
                            glyph: "↑"
                            tip: qsTr("Move earlier")
                            enabled: !!slot.step && slot.step.index > 0
                            onActivated: inspector.moveStep(slot.step.name,
                                                            slot.step.index - 1)
                        }
                        StepButton {
                            glyph: "↓"
                            tip: qsTr("Move later")
                            enabled: !!slot.step
                                     && slot.step.index < slot.step.last
                            onActivated: inspector.moveStep(slot.step.name,
                                                            slot.step.index + 1)
                        }
                        StepButton {
                            glyph: "×"
                            tip: qsTr("Remove step")
                            onActivated: inspector.removeStep(slot.step.name)
                        }
                    }
                }

                Column {
                    visible: group.opened
                    width: parent.width
                    spacing: root.gap

                    Repeater {
                        model: group.opened ? group.modelData.items : []
                        InspectorField {
                            required property var modelData
                            spec: modelData
                            width: groupBody.width
                            labelWidth: root.labelWidth
                        }
                    }
                }

                // A VarSet's variables (a template's variables card), and
                // a way to add one when a single VarSet is selected.
                Column {
                    id: variablesColumn
                    visible: group.opened && !!group.modelData.variables
                    width: parent.width
                    spacing: root.gap

                    FontMetrics {
                        id: nameMetrics
                        font.pixelSize: theme.fontSmall
                    }
                    readonly property real widestName: {
                        var widest = 0;
                        var items = group.modelData.variables || [];
                        for (var i = 0; i < items.length; ++i)
                            widest = Math.max(widest, nameMetrics.advanceWidth(
                                                  items[i].label || ""));
                        return Math.ceil(widest);
                    }

                    Repeater {
                        model: group.opened && group.modelData.variables
                               ? group.modelData.variables : []
                        VariableField {
                            required property var modelData
                            spec: modelData
                            width: groupBody.width
                            nameWidth: variablesColumn.widestName
                            editable: !!group.modelData.editable
                        }
                    }

                    Repeater {
                        model: group.opened && group.modelData.variables
                               && group.modelData.editable ? 1 : 0
                        VariableField {
                            width: groupBody.width
                            adding: true
                        }
                    }
                }

                // A template's columns, one per side of an extrusion,
                // one under the other; headed when there are two.
                Repeater {
                    model: group.opened && group.modelData.columns
                           ? group.modelData.columns : []

                    Column {
                        id: column
                        required property var modelData
                        width: groupBody.width
                        spacing: root.gap

                        Text {
                            visible: column.modelData.title.length > 0
                            text: column.modelData.title
                            font.pixelSize: theme.fontAside
                            font.bold: true
                            color: theme.textDim
                        }
                        Repeater {
                            model: column.modelData.items
                            InspectorField {
                                required property var modelData
                                spec: modelData
                                width: column.width
                                labelWidth: root.labelWidth
                            }
                        }
                    }
                }

                Column {
                    visible: group.opened && !!group.modelData.after
                             && group.modelData.after.length > 0
                    width: parent.width
                    spacing: root.gap

                    Repeater {
                        model: group.opened && group.modelData.after
                               ? group.modelData.after : []
                        InspectorField {
                            required property var modelData
                            spec: modelData
                            width: groupBody.width
                            labelWidth: root.labelWidth
                        }
                    }
                }

                Text {
                    visible: group.opened && !!group.modelData.hint
                    width: parent.width
                    text: group.modelData.hint || ""
                    wrapMode: Text.Wrap
                    font.pixelSize: group.banner ? theme.fontSmall
                                                 : theme.fontAside
                    color: group.banner ? theme.text : theme.textDim
                }

                // A step's own cards, as on its own feature: each headed
                // one opens and closes, and closes to its summary.
                Repeater {
                    model: group.opened && group.modelData.sections
                           ? group.modelData.sections : []
                    StepCard {
                        required property var modelData
                        spec: modelData
                        width: groupBody.width
                    }
                }
            }
        }
        }
    }

    //: A step let go after a drag: it takes the place of the step it is over.
    function dropStep(slot) {
        var centre = slot.y + slot.height / 2 + slot.dragged;
        var over = groups.itemAtIndex(groups.indexAt(root.width / 2, centre));
        var to = over && over.step ? over.step.index
               : slot.dragged < 0 ? 0 : slot.step.last;
        if (to !== slot.step.index)
            inspector.moveStep(slot.step.name, to);
    }

    // Not "Section": PySide takes a QML type by that name for a Qt enum,
    // and hands back the enum for its items (test_inspector_qml crashed).
    component StepCard: Column {
        id: section
        property var spec: ({})
        readonly property bool headed: spec.heading !== false
        property bool opened: !!spec.open || !headed
        readonly property var fields: (spec.items || []).concat(
            (spec.columns || []).reduce(function (all, column) {
                return all.concat(column.items);
            }, []), spec.after || [])

        spacing: root.gap

        Rectangle {
            width: section.width
            height: 1
            color: theme.border
        }
        Row {
            visible: section.headed
            width: section.width
            spacing: 5
            Disclosure {
                anchors.verticalCenter: parent.verticalCenter
                expanded: section.opened
                onToggled: section.toggle()
            }
            Text {
                text: section.spec.title || ""
                font.pixelSize: theme.fontSmall
                font.bold: true
                font.underline: sectionHover.hovered
                color: theme.text
                HoverHandler { id: sectionHover }
                TapHandler { onTapped: section.toggle() }
            }
            Text {
                visible: !section.opened
                width: parent.width - x
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
                text: section.spec.summary || ""
                font.pixelSize: theme.fontSmall
                color: theme.textDim
            }
        }
        Repeater {
            model: section.opened ? section.fields : []
            InspectorField {
                required property var modelData
                spec: modelData
                width: section.width
                labelWidth: root.labelWidth
            }
        }
        Text {
            visible: section.opened && !!section.spec.hint
            width: section.width
            text: section.spec.hint || ""
            wrapMode: Text.Wrap
            font.pixelSize: theme.fontAside
            color: theme.textDim
        }

        function toggle() {
            section.opened = !section.opened;
            inspector.setGroupOpen(section.spec.name, section.opened);
        }
    }

    component StepButton: Rectangle {
        id: stepButton
        property string glyph: ""
        property string tip: ""
        signal activated()

        width: theme.fieldHeight - 4
        height: width
        radius: 3
        opacity: enabled ? 1.0 : 0.4
        color: stepTap.pressed ? theme.pressed
             : stepHover.hovered && enabled ? theme.hover : "transparent"
        activeFocusOnTab: enabled
        border.width: activeFocus ? 2 : 0
        border.color: theme.accent
        Text {
            anchors.centerIn: parent
            text: stepButton.glyph
            font.pixelSize: theme.fontRow
            color: stepHover.hovered ? theme.text : theme.textDim
        }
        HoverHandler { id: stepHover; enabled: stepButton.enabled }
        TapHandler {
            id: stepTap
            enabled: stepButton.enabled
            onTapped: stepButton.activated()
        }
        Keys.onSpacePressed: stepButton.activated()
        NxtToolTip { shown: stepHover.hovered; text: stepButton.tip }
        Accessible.role: Accessible.Button
        Accessible.name: stepButton.tip
    }

    Text {
        anchors.centerIn: groups
        visible: groups.count === 0 && !root.bare
        text: inspector.title.length === 0 ? qsTr("Select an object")
                                      : qsTr("No matching properties")
        font.pixelSize: theme.fontSmall
        font.italic: true
        color: theme.textDim
    }
}
