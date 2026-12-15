import QtQuick
import QtQuick.Effects

// A sketch's constraints drawn over the 3D view while it is edited.
// `relations.dims` says what each dimension is (value, look) and
// `relations.dimPlaces` where it is drawn (label x, y; lines and arrows as
// flat x, y lists); `relations.pills` and `relations.pillPlaces` do the
// same for relation pills, placed by Python clear of geometry. Places
// change on every camera move and only move items, never rebuild them.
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

    //: How much of a faded dimension shows.
    readonly property real fadedOpacity: 0.35
    //: How much of a dimension's lines show when it isn't picked: the
    //: label carries the value, the lines only say what it measures.
    readonly property real lineOpacity: 1
    readonly property real pillHeight: theme.chipHeight * relations.scale
    readonly property int pillFont: Math.round(theme.fontRow * relations.scale)
    readonly property real arrowLength: pillHeight * 0.45
    //: The halo behind a value without its pill: dark under light ink,
    //: light under dark ink; and how soft it is.
    readonly property color halo: theme.dimension.hslLightness > 0.5
                                  ? Qt.rgba(0, 0, 0, 0.9) : Qt.rgba(1, 1, 1, 0.9)
    readonly property real haloBlur: 0.25
    readonly property real arrowWidth: arrowLength * 0.35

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

    Canvas {
        id: lines
        anchors.fill: parent
        renderStrategy: Canvas.Cooperative

        // Clears every dimension label's pill area, shown or not, so no
        // line runs under a value.
        function knockOutLabels(g) {
            g.globalAlpha = 1
            g.globalCompositeOperation = "destination-out"
            g.fillStyle = "black"
            for (var i = 0; i < dimLabels.count; ++i) {
                var label = dimLabels.itemAt(i)
                if (!label)
                    continue
                g.beginPath()
                g.roundedRect(label.x, label.y, label.width, label.height,
                              label.radius, label.radius)
                g.fill()
            }
            g.globalCompositeOperation = "source-over"
        }

        // The geometry a relation ties, drawn over the sketch while the
        // relation is hovered or selected: shown, never selected itself,
        // so Delete removes the relation and not its geometry.
        function paintTies(g) {
            g.globalAlpha = 1
            g.setLineDash([])
            g.strokeStyle = theme.accent
            g.lineWidth = 3
            var pills = relations.pills
            var places = overlay.pillSpots
            for (var m = 0; m < pills.length && m < places.length; ++m) {
                var mark = pills[m]
                if (!mark.chosen && m !== overlay.hoveredMark)
                    continue
                var paths = places[m].paths
                for (var p = 0; p < paths.length; ++p) {
                    var path = paths[p]
                    g.beginPath()
                    g.moveTo(path[0], path[1])
                    for (var i = 2; i + 1 < path.length; i += 2)
                        g.lineTo(path[i], path[i + 1])
                    g.stroke()
                }
            }
        }

        onPaint: {
            var g = getContext("2d")
            g.reset()
            paintTies(g)
            var dims = relations.dims
            var spots = overlay.dimSpots
            for (var d = 0; d < dims.length && d < spots.length; ++d) {
                var dim = dims[d]
                var spot = spots[d]
                g.globalAlpha = dim.look === overlay.plain ? overlay.lineOpacity
                              : dim.look === overlay.faded
                              ? overlay.lineOpacity * overlay.fadedOpacity : 1
                g.strokeStyle = overlay.ink(dim.look)
                g.fillStyle = g.strokeStyle
                g.lineWidth = overlay.strokeWidth(dim.look)
                g.setLineDash(dim.driving ? [] : [4, 3])
                g.beginPath()
                var segments = spot.lines
                for (var i = 0; i + 3 < segments.length; i += 4) {
                    g.moveTo(segments[i], segments[i + 1])
                    g.lineTo(segments[i + 2], segments[i + 3])
                }
                g.stroke()
                var arrows = spot.arrows
                for (var a = 0; a + 3 < arrows.length; a += 4) {
                    var x = arrows[a], y = arrows[a + 1]
                    var dx = arrows[a + 2], dy = arrows[a + 3]
                    var bx = x - dx * overlay.arrowLength, by = y - dy * overlay.arrowLength
                    g.beginPath()
                    g.moveTo(x, y)
                    g.lineTo(bx - dy * overlay.arrowWidth, by + dx * overlay.arrowWidth)
                    g.lineTo(bx + dy * overlay.arrowWidth, by - dx * overlay.arrowWidth)
                    g.closePath()
                    g.fill()
                }
            }
            knockOutLabels(g)
        }

        Connections {
            target: relations
            function onMoved() { lines.requestPaint() }
        }

        Connections {
            target: overlay
            function onHoveredMarkChanged() { lines.requestPaint() }
        }
    }

    // Soft halos under the values drawn without their pill, so they
    // read over whatever the 3D view shows: each value outlined in the
    // halo colour, then all of them blurred in one pass. One layer for
    // every label costs a fraction of a layer per label.
    Item {
        id: halos
        anchors.fill: parent
        layer.enabled: true
        layer.effect: MultiEffect {
            blurEnabled: true
            blur: overlay.haloBlur
        }

        Repeater {
            model: relations.dims

            Text {
                readonly property var place: overlay.dimSpots[index] || ({})
                visible: index !== overlay.hoveredDim
                         && (modelData.look === overlay.plain
                             || modelData.look === overlay.faded)
                x: (place.x || 0) - width / 2
                y: (place.y || 0) - height / 2
                opacity: modelData.look === overlay.faded
                         ? overlay.fadedOpacity : 1
                text: modelData.text
                font.pixelSize: overlay.pillFont
                color: overlay.halo
                style: Text.Outline
                styleColor: overlay.halo
            }
        }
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

            readonly property var place: overlay.dimSpots[index] || ({})
            x: (place.x || 0) - width / 2
            y: (place.y || 0) - height / 2
            width: dimText.implicitWidth + height
            height: overlay.pillHeight
            radius: height / 2
            opacity: modelData.look === overlay.faded ? overlay.fadedOpacity : 1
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
            x: (place.x || 0) - width / 2
            y: (place.y || 0) - height / 2
            width: glyphRow.implicitWidth + height * 0.6
            height: Math.max(glyphRow.implicitHeight, overlay.pillFont * 1.3)
            radius: height / 2
            opacity: place.opacity === undefined ? 1 : place.opacity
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

                        Canvas {
                            visible: glyph.drawn
                            anchors.fill: parent
                            readonly property color ink:
                                glyph.parent.parent.ink
                            onInkChanged: requestPaint()
                            onWidthChanged: requestPaint()
                            onPaint: {
                                const g = getContext("2d");
                                const w = width, h = height;
                                const stroke = Math.max(1.3, h * 0.11);
                                const r = h * 0.3;
                                const base = h - stroke;
                                g.reset();
                                g.strokeStyle = ink;
                                g.lineWidth = stroke;
                                g.lineCap = "round";
                                g.beginPath();
                                g.arc(w / 2, base - r, r, 0, 2 * Math.PI);
                                g.stroke();
                                g.beginPath();
                                g.moveTo(stroke, base);
                                g.lineTo(w - stroke, base);
                                g.stroke();
                            }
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
