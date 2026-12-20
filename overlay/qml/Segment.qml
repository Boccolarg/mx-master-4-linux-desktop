import QtQuick

// One ring segment: a filled annular wedge (painted on a Canvas) plus an
// icon and label positioned at its angular center. Highlight is animated.
Item {
    id: seg
    anchors.fill: parent

    // --- inputs -----------------------------------------------------------
    property real centerX: width / 2
    property real centerY: height / 2
    property real innerRadius: 70
    property real outerRadius: 230
    property real startAngle: 0   // degrees, 0 = 3 o'clock (Qt convention)
    property real sweep: 60        // degrees
    property bool highlighted: false
    // A group slot (opens a fan around the ring) and whether its fan is open:
    // a short arc along its outer edge says so. A slot that opens another
    // ring has a small chevron pointing outward there instead.
    property bool group: false
    property bool open: false
    property bool submenu: false
    // A Window switcher slot for the window the ring was opened over: a dot
    // by its outer edge.
    property bool current: false
    property string label: ""
    property string iconName: ""
    // Fill alpha of the wedge ([radial] opacity; 1.0 = solid) and the opacity
    // of its icon + label (follows fillAlpha or stays 1.0, per config).
    property real fillAlpha: 0.82
    property real contentOpacity: 1.0
    // The ring's size (1.0 = 460 px across): icons, text and marks follow it.
    property real s: 1.0

    // Color scheme. The highlight never drops below 0.85 so the hovered wedge
    // stays obvious even on a very translucent ring.
    readonly property color baseColor: Qt.rgba(0.12, 0.13, 0.18, fillAlpha)
    readonly property color hiColor: Qt.rgba(0.20, 0.55, 0.95, Math.max(fillAlpha, 0.85))

    // Mid-angle of this wedge, used to place the icon/label.
    readonly property real midDeg: startAngle + sweep / 2
    readonly property real midRad: midDeg * Math.PI / 180.0
    // How far toward the hub the icon and label sit from the wedge's middle.
    property real contentInset: 0
    readonly property real labelRadius: (innerRadius + outerRadius) / 2 - contentInset
    readonly property real iconSize: 40 * s
    // The widest the label can be and stay inside the wedge: the wedge's
    // chord where the text sits (between the icon and the hub, where the
    // wedge is narrowest), a little inside its sides. Longer names wrap onto
    // a second line, then elide. A wedge wider than half the ring is never
    // that narrow (its chord shrinks again past 180 degrees): the widest.
    readonly property real textRadius: labelRadius - iconSize / 2
    readonly property real labelWidth: Math.max(36 * s, Math.min(104 * s,
        2 * textRadius * Math.sin(Math.min(180, Math.max(0, sweep)) / 2 * Math.PI / 180)
        - 12 * s))

    // The wedge, painted with QPainter (a Canvas), not Qt Quick Shapes: Shapes
    // cut a filled path into triangles, and on some GPUs pixels along their
    // shared edges are missed, showing the background as specks in every
    // wedge. A painted path has no such seams and is antialiased.
    Canvas {
        id: wedge
        anchors.fill: parent
        antialiasing: true

        property color fill: seg.highlighted ? seg.hiColor
                            : seg.open ? Qt.rgba(0.16, 0.30, 0.50, Math.max(seg.fillAlpha, 0.85))
                            : seg.baseColor
        property color edge: Qt.rgba(1, 1, 1, seg.highlighted ? 0.85 : 0.18 * seg.fillAlpha)
        property real edgeWidth: seg.highlighted ? 2.5 : 1.0
        // The group arc or the sub-ring chevron: dim at rest, bright when the
        // slot is highlighted (or its fan is open).
        property real marker: !(seg.group || seg.submenu || seg.current)
                              ? 0 : (seg.open || seg.highlighted ? 1 : 0.6)
        onMarkerChanged: requestPaint()
        Behavior on fill { ColorAnimation { duration: 120 } }
        Behavior on edgeWidth { NumberAnimation { duration: 120 } }

        // Repaint whenever the look or the geometry changes.
        onFillChanged: requestPaint()
        onEdgeChanged: requestPaint()
        onEdgeWidthChanged: requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Connections {
            target: seg
            function onStartAngleChanged() { wedge.requestPaint(); }
            function onSweepChanged() { wedge.requestPaint(); }
            function onInnerRadiusChanged() { wedge.requestPaint(); }
            function onOuterRadiusChanged() { wedge.requestPaint(); }
            function onCenterXChanged() { wedge.requestPaint(); }
            function onCenterYChanged() { wedge.requestPaint(); }
        }

        // A colour as CSS rgba(), which keeps its alpha.
        function css(c) {
            return "rgba(" + Math.round(c.r * 255) + "," + Math.round(c.g * 255) + ","
                   + Math.round(c.b * 255) + "," + c.a + ")";
        }

        onPaint: {
            const ctx = getContext("2d");
            ctx.reset();
            // Angles in radians, 0 = 3 o'clock, clockwise (screen y points down).
            const a0 = seg.startAngle * Math.PI / 180;
            const a1 = (seg.startAngle + seg.sweep) * Math.PI / 180;
            ctx.beginPath();
            if (seg.sweep >= 359.99) {
                // A ring's only slot: the whole ring, with no gap and no
                // radial edge (the inner circle runs the other way: a hole).
                ctx.arc(seg.centerX, seg.centerY, seg.outerRadius, 0, 2 * Math.PI, false);
                ctx.moveTo(seg.centerX + seg.innerRadius, seg.centerY);
                ctx.arc(seg.centerX, seg.centerY, seg.innerRadius, 2 * Math.PI, 0, true);
            } else {
                ctx.arc(seg.centerX, seg.centerY, seg.outerRadius, a0, a1, false);
                ctx.arc(seg.centerX, seg.centerY, seg.innerRadius, a1, a0, true);
                ctx.closePath();
            }
            ctx.fillStyle = css(fill);
            ctx.fill();
            ctx.lineWidth = edgeWidth;
            ctx.lineJoin = "round";
            ctx.strokeStyle = css(edge);
            ctx.stroke();
            if (marker > 0) {
                const mid = (a0 + a1) / 2;
                ctx.beginPath();
                if (seg.current) {
                    // A dot by the outer edge: "you are here".
                    const r = seg.outerRadius - 10 * seg.s;
                    ctx.arc(seg.centerX + r * Math.cos(mid),
                            seg.centerY + r * Math.sin(mid),
                            3.5 * seg.s, 0, 2 * Math.PI, false);
                    ctx.fillStyle = seg.highlighted
                        ? "rgba(255,255,255," + marker + ")"
                        : "rgba(137,180,250," + marker + ")";
                    ctx.fill();
                    return;
                }
                if (seg.group) {
                    // A short arc along the outer edge, centred on the wedge.
                    const half = (a1 - a0) * 0.18;
                    ctx.arc(seg.centerX, seg.centerY, seg.outerRadius - 6 * seg.s,
                            mid - half, mid + half, false);
                } else {
                    // A chevron by the outer edge, pointing out: "goes deeper".
                    const tip = seg.outerRadius - 7 * seg.s;
                    const base = seg.outerRadius - 18 * seg.s;
                    const spread = 10 * seg.s / base;
                    ctx.moveTo(seg.centerX + base * Math.cos(mid - spread),
                               seg.centerY + base * Math.sin(mid - spread));
                    ctx.lineTo(seg.centerX + tip * Math.cos(mid),
                               seg.centerY + tip * Math.sin(mid));
                    ctx.lineTo(seg.centerX + base * Math.cos(mid + spread),
                               seg.centerY + base * Math.sin(mid + spread));
                }
                ctx.lineWidth = 3 * seg.s;
                ctx.lineCap = "round";
                ctx.lineJoin = "round";
                ctx.strokeStyle = seg.highlighted
                    ? "rgba(255,255,255," + marker + ")"
                    : "rgba(137,180,250," + marker + ")";
                ctx.stroke();
            }
        }
    }

    // Icon + label at the wedge mid-angle. Only the icon grows when the wedge
    // is highlighted, so the label always keeps inside the wedge.
    Column {
        spacing: 4 * seg.s
        width: Math.max(seg.labelWidth, seg.iconSize)
        x: seg.centerX + seg.labelRadius * Math.cos(seg.midRad) - width / 2
        y: seg.centerY + seg.labelRadius * Math.sin(seg.midRad) - height / 2
        opacity: seg.contentOpacity

        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            width: seg.iconSize; height: seg.iconSize
            fillMode: Image.PreserveAspectFit
            scale: seg.highlighted ? 1.12 : 1.0
            Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutBack } }
            // Theme icon by name; missing icons resolve to nothing (no crash).
            source: seg.iconName.length ? ("image://theme/" + seg.iconName) : ""
            visible: status === Image.Ready
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            width: seg.labelWidth
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            lineHeight: 0.95
            text: seg.label
            color: "white"
            font.pixelSize: 13 * seg.s
            font.bold: seg.highlighted
        }
    }
}
