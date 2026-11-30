import QtQuick

// Row status: 1 hollow ring (under-constrained), 2 triangle + ! (redundant),
// 3 disc + ! (error); a snowflake while frozen. No x: it would read as a
// close button.
Item {
    id: mark

    property int level: 0
    //: Frozen (Std_ToggleFreeze): shown in place of a level below 2.
    property bool frozen: false
    readonly property bool flake: frozen && level < 2
    property bool active: false
    property int size: theme.markSize

    signal clicked()
    // With Ctrl held: the row opens the Property Inspector instead.
    signal ctrlClicked()

    visible: level > 0 || frozen
    implicitWidth: size
    implicitHeight: size

    onLevelChanged: canvas.item && canvas.item.requestPaint()
    onFlakeChanged: canvas.item && canvas.item.requestPaint()

    // Painted only when there is something to mark.
    Loader {
        id: canvas
        anchors.fill: parent
        active: mark.visible
        sourceComponent: Component {
            Canvas {
                anchors.fill: parent
                antialiasing: true
                opacity: (hover.hovered || mark.active) ? 1.0 : 0.85

                onPaint: {
                    var ctx = getContext("2d");
                    ctx.reset();
                    var c = width / 2;
                    var r = width * 0.40;

                    if (mark.flake) {
                        // Three strokes through the centre, a short barb
                        // near each end.
                        ctx.strokeStyle = theme.link;
                        ctx.lineWidth = Math.max(1.2, width * 0.11);
                        ctx.lineCap = "round";
                        for (var k = 0; k < 6; ++k) {
                            var a = k * Math.PI / 3;
                            var ex = c + r * Math.cos(a), ey = c + r * Math.sin(a);
                            ctx.beginPath();
                            ctx.moveTo(c, c);
                            ctx.lineTo(ex, ey);
                            var bx = c + r * 0.6 * Math.cos(a);
                            var by = c + r * 0.6 * Math.sin(a);
                            for (var side = -1; side <= 1; side += 2) {
                                var b = a + side * Math.PI / 4;
                                ctx.moveTo(bx, by);
                                ctx.lineTo(bx + r * 0.3 * Math.cos(b),
                                           by + r * 0.3 * Math.sin(b));
                            }
                            ctx.stroke();
                        }
                        return;
                    }
                    if (mark.level <= 0)
                        return;

                    if (mark.level === 1) {
                        ctx.strokeStyle = theme.textDim;
                        ctx.lineWidth = Math.max(1.4, width * 0.13);
                        ctx.beginPath();
                        ctx.arc(c, c, r * 0.86, 0, 2 * Math.PI);
                        ctx.stroke();
                        return;
                    }

                    var ink = mark.level >= 3 ? theme.danger : theme.warning;
                    ctx.fillStyle = ink;
                    ctx.strokeStyle = ink;

                    if (mark.level >= 3) {
                        ctx.beginPath();
                        ctx.arc(c, c, r, 0, 2 * Math.PI);
                        ctx.fill();

                        ctx.strokeStyle = theme.markInk;
                        ctx.lineWidth = Math.max(1.4, width * 0.13);
                        ctx.lineCap = "round";
                        ctx.beginPath();
                        ctx.moveTo(c, c - r * 0.55);
                        ctx.lineTo(c, c + r * 0.12);
                        ctx.stroke();
                        ctx.beginPath();
                        ctx.moveTo(c, c + r * 0.50);
                        ctx.lineTo(c, c + r * 0.53);
                        ctx.stroke();
                    } else {
                        // Nudged down so the visual centre sits on the row's.
                        var h = r * 1.95;
                        var w = r * 2.15;
                        var top = c - h / 2 + r * 0.12;
                        ctx.beginPath();
                        ctx.moveTo(c, top);
                        ctx.lineTo(c + w / 2, c + h / 2);
                        ctx.lineTo(c - w / 2, c + h / 2);
                        ctx.closePath();
                        ctx.lineJoin = "round";
                        ctx.lineWidth = width * 0.12;
                        ctx.fill();
                        ctx.stroke();

                        ctx.strokeStyle = theme.markInk;
                        ctx.lineWidth = Math.max(1.3, width * 0.12);
                        ctx.lineCap = "round";
                        ctx.beginPath();
                        ctx.moveTo(c, top + h * 0.34);
                        ctx.lineTo(c, top + h * 0.66);
                        ctx.stroke();
                        ctx.beginPath();
                        ctx.moveTo(c, top + h * 0.82);
                        ctx.lineTo(c, top + h * 0.84);
                        ctx.stroke();
                    }
                }
            }
        }
    }

    HoverHandler { id: hover }
    TapHandler {
        onTapped: {
            if (point.modifiers & Qt.ControlModifier)
                mark.ctrlClicked();
            else
                mark.clicked();
        }
    }
}
