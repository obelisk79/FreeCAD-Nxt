import QtQuick

// A sketch's constraint labels over the 3D view while it is edited, for
// hit tests only: Coin draws them (sketch_labels.py) with their lines
// (sketch_lines.py) in the sketch's plane, so every label item here is
// invisible (opacity 0) and only the corner chips show. `relations.dims` says what each dimension is (value, look) and
// `relations.dimPlaces` where its label is, in sketch (x, y);
// `relations.pills` and `relations.pillPlaces` do the same for relation
// pills, placed by Python clear of geometry. Each layout sends
// `relations.view`, the sketch-to-pixel map every item reads its place
// through; a moving camera sends nothing.
// The chip in the corner cycles which relation pills show. The view
// never takes the mouse itself: Python asks `dimensionAt`, `pressAt`
// and `doubleAt`.
Item {
    id: overlay
    //: Sketcher's Tangent relation, as sketch_relations.GLYPHS names it;
    //: drawn rather than set in type.
    readonly property string tangentGlyph: "\u2312"

    //: Looks, as sketch_overlay.py numbers them.
    readonly property int plain: 0
    readonly property int focused: 1
    readonly property int faded: 2
    readonly property int selected: 3
    readonly property int hovered: 4
    //: The relation mark under the pointer, by its place in the list.
    property int hoveredMark: -1
    //: The dimension label under the pointer, by its place in the list.
    property int hoveredDim: -1
    //: The places, read from Python once per move: each read of a
    //: bridge list converts all of it, so items share these copies.
    readonly property var dimSpots: relations.dimPlaces
    readonly property var pillSpots: relations.pillPlaces
    //: The sketch-to-pixel map, as sketch_overlay.py's _view_rows.
    readonly property var view: relations.view

    // Sketch (x, y) to overlay pixels; off-view while there is no map.
    function at(place) {
        var m = view
        if (!m || m.length < 12 || place.sx === undefined)
            return Qt.point(-1e6, -1e6)
        var x = place.sx, y = place.sy
        var w = m[6] * x + m[7] * y + m[8]
        return Qt.point(((m[0] * x + m[1] * y + m[2]) / w + 1) * m[9],
                        m[11] - ((m[3] * x + m[4] * y + m[5]) / w + 1) * m[10])
    }

    //: How much of a faded dimension shows.
    readonly property real fadedOpacity: 0.35
    readonly property real pillHeight: theme.chipHeight * relations.scale
    readonly property int pillFont: Math.round(theme.fontRow * relations.scale)

    function ink(look) {
        return look === plain || look === faded ? theme.dimension : theme.accent
    }

    // The selection's dimensions draw heavier than the pointer's.
    function strokeWidth(look) {
        return look === selected || look === focused ? 2 : 1
    }

    function modeText(mode) {
        return mode === "contextual" ? qsTr("Relations: contextual")
             : mode === "off" ? qsTr("Relations: off")
             : qsTr("Relations: always")
    }

    function hits(item, x, y) {
        return item && item.visible && item.contains(item.mapFromItem(overlay, x, y))
    }

    function dimAt(x, y) {
        for (var i = dimLabels.count - 1; i >= 0; --i)
            if (hits(dimLabels.itemAt(i), x, y))
                return dimLabels.itemAt(i)
        return null
    }

    // True when a pill or the chip is at (x, y), after acting on it.
    function pressAt(x, y) {
        if (hits(styleChip, x, y)) {
            relations.toggleStyle()
            return true
        }
        if (hits(chip, x, y)) {
            relations.cycleMode()
            return true
        }
        for (var i = 0; i < relationPills.count; ++i) {
            var pill = relationPills.itemAt(i)
            if (hits(pill, x, y)) {
                relations.selectRelation(pill.indices)
                return true
            }
        }
        var dim = dimAt(x, y)
        if (dim) {
            relations.selectConstraints([dim.constraint])
            return true
        }
        return false
    }

    // Marks the relation glyph at (x, y) as hovered; true if there is one.
    function hoverAt(x, y) {
        hoveredMark = -1
        hoveredDim = -1
        for (var i = 0; i < relationPills.count; ++i)
            if (hits(relationPills.itemAt(i), x, y)) {
                hoveredMark = i
                return true
            }
        for (var d = dimLabels.count - 1; d >= 0; --d)
            if (hits(dimLabels.itemAt(d), x, y)) {
                hoveredDim = d
                return true
            }
        return false
    }

    // The constraint whose dimension label is at (x, y), or -1.
    function dimensionAt(x, y) {
        var dim = dimAt(x, y)
        return dim ? dim.constraint : -1
    }

    // True when a dimension's label is at (x, y): its value opens.
    function doubleAt(x, y) {
        var dim = dimAt(x, y)
        if (dim) {
            relations.editValue(dim.constraint)
            return true
        }
        return pressAt(x, y)
    }

    Repeater {
        id: dimLabels
        model: relations.dims

        // The value on an invisible pill that keeps lines from under it;
        // the pill shows under the pointer and while the dimension is
        // selected or on selected geometry.
        Rectangle {
            readonly property int constraint: modelData.index
            readonly property bool hovered: index === overlay.hoveredDim
            readonly property bool picked: modelData.look !== overlay.plain
                                           && modelData.look !== overlay.faded

            readonly property point spot:
                overlay.at(overlay.dimSpots[index] || ({}))
            x: spot.x - width / 2
            y: spot.y - height / 2
            width: dimText.implicitWidth + height
            height: overlay.pillHeight
            radius: height / 2
            opacity: 0      // drawn by Coin: sketch_labels.py
            readonly property bool shown: hovered || picked

            color: shown ? Qt.rgba(theme.pill.r, theme.pill.g, theme.pill.b, 0.88)
                         : "transparent"
            border.width: shown ? overlay.strokeWidth(modelData.look) : 0
            border.color: picked ? theme.accent : theme.pillBorder

            Text {
                id: dimText
                anchors.centerIn: parent
                text: modelData.text
                font.pixelSize: overlay.pillFont
                font.strikeout: !modelData.active
                font.weight: parent.picked ? Font.DemiBold : Font.Normal
                color: parent.picked ? theme.accent
                     : modelData.driving ? theme.dimension : theme.textDim
            }
        }
    }

    Repeater {
        id: relationPills
        model: relations.pills

        // A bare glyph: only dimensions get a pill, so the two read apart.
        // Under the pointer it gets a hover backdrop: it can be clicked.
        Rectangle {
            readonly property var indices: modelData.indices
            readonly property var ties: modelData.ties
            readonly property bool hovered: index === overlay.hoveredMark

            readonly property color ink: modelData.selected || hovered
                                         ? theme.accent : theme.text

            readonly property var place: overlay.pillSpots[index] || ({})
            readonly property point spot: overlay.at(place)
            x: spot.x - width / 2
            y: spot.y - height / 2
            width: glyphRow.implicitWidth + height * 0.6
            height: Math.max(glyphRow.implicitHeight, overlay.pillFont * 1.3)
            radius: height / 2
            opacity: 0      // drawn by Coin: sketch_labels.py
            color: hovered ? theme.hover : "transparent"
            border.width: hovered ? 1 : 0
            border.color: theme.accent

            Row {
                id: glyphRow
                anchors.centerIn: parent
                spacing: 1

                Repeater {
                    // One glyph per relation; tangency is drawn (CAD's
                    // circle on a line), no font has that symbol.
                    model: Array.from(modelData.glyphs)

                    Item {
                        id: glyph
                        required property string modelData
                        readonly property bool drawn:
                            modelData === overlay.tangentGlyph
                        implicitWidth: drawn ? overlay.pillFont * 1.05
                                             : glyphText.implicitWidth
                        implicitHeight: drawn ? overlay.pillFont * 1.1
                                              : glyphText.implicitHeight

                        Text {
                            id: glyphText
                            visible: !glyph.drawn
                            anchors.centerIn: parent
                            text: glyph.modelData
                            color: glyph.parent.parent.ink
                            font.pixelSize: overlay.pillFont
                            font.weight: Font.DemiBold
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        id: chip
        visible: relations.nxtStyle
        x: styleChip.x + styleChip.width + theme.rowPad
        y: styleChip.y
        width: chipText.implicitWidth + height
        height: overlay.pillHeight
        radius: height / 2
        color: Qt.rgba(theme.pill.r, theme.pill.g, theme.pill.b, 0.82)
        border.width: 1
        border.color: theme.pillBorder

        Text {
            id: chipText
            anchors.centerIn: parent
            text: overlay.modeText(relations.mode)
            color: theme.text
            font.pixelSize: overlay.pillFont
        }
    }

    Rectangle {
        id: styleChip
        x: theme.rowPad * 2
        y: overlay.height - height - theme.rowPad * 2
        width: styleText.implicitWidth + height
        height: overlay.pillHeight
        radius: height / 2
        color: Qt.rgba(theme.pill.r, theme.pill.g, theme.pill.b, 0.82)
        border.width: 1
        border.color: theme.pillBorder

        Text {
            id: styleText
            anchors.centerIn: parent
            text: relations.nxtStyle ? qsTr("Style: Nxt") : qsTr("Style: FreeCAD")
            color: theme.text
            font.pixelSize: overlay.pillFont
        }
    }
}
