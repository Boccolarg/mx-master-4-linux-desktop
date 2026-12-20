import QtQuick
import QtQuick.Shapes

// Root overlay surface. Translucent full-window; the ring is centered. Pointer
// angle drives Radial.highlightFromAngle; release commits; Escape / outside
// click cancels; right-click / Backspace goes back to the parent ring.
// "Radial" is the RadialController context property from C++.
//
// A media ring (Radial.mediaMode) also shows the playing track and its cover
// ("Media", the MprisController) above the ring, and a volume gauge ("Volume",
// the VolumeController) around it: drag the gauge or turn the wheel to change
// the volume, tilt or turn the thumb wheel to seek. Opened on its own, its hub
// plays or pauses over the cover; as a sub-ring the hub goes back.
//
// A group slot (Radial.segments[i].group) fans its ring's slots out around
// the ring beside it when picked (Radial.expandedIndex, Radial.childSegments);
// the main ring stays open, and right-click or a click outside folds the fan.
Rectangle {
    id: root
    color: "transparent"
    focus: true

    // Geometry of the ring. The window leaves a margin around it for an open
    // group's fan, and a media ring's track line and volume gauge. Everything
    // is drawn at the size "s" ([radial] size: the ring takes a share of the
    // height of the screen it opens on; 1.0 = 460 px across).
    readonly property real s: ringScale
    readonly property real cx: width / 2
    readonly property real cy: height / 2
    readonly property real innerRadius: 72 * s
    readonly property real outerRadius: 230 * s
    // Dead-zone radius: pointer inside this targets the center hub.
    readonly property real deadZone: innerRadius

    readonly property bool media: Radial.mediaMode
    readonly property color accent: Qt.rgba(0.20, 0.55, 0.95, 0.95)
    readonly property color panelColor: Qt.rgba(0.10, 0.11, 0.16,
                                                 Math.max(ringOpacity, 0.85))

    // Volume gauge: an arc just outside the ring, 300 degrees clockwise from
    // 7 o'clock to 5 o'clock (angles clockwise from 12 o'clock); the gap at
    // 6 o'clock holds the level.
    readonly property real gaugeRadius: outerRadius + 18 * s
    readonly property real gaugeStart: 210
    readonly property real gaugeSweep: 300
    readonly property bool showGauge: media && Volume.available
    readonly property real volumeFrac: Math.max(0, Math.min(1, Volume.percent / 100))

    // An open group's fan: a band just outside the ring (outside the volume
    // gauge in a media ring), one wedge per slot, centred on the group's slot.
    // Angles here are clockwise from 12 o'clock.
    readonly property bool fanOpen: Radial.expandedIndex >= 0 && fanCount > 0
    readonly property int fanCount: Radial.childSegments.length
    readonly property real fanInner: (media ? gaugeRadius + 14 * s : outerRadius) + 10 * s
    readonly property real fanOuter: fanInner + 116 * s
    readonly property real fanStep: fanCount > 0 ? Math.min(26, 360 / fanCount) : 0
    readonly property real fanStart: Radial.expandedIndex * 360 / Math.max(1, rep.count)
                                     - fanCount * fanStep / 2

    // Open animation driver (0 -> 1).
    property real openProgress: 0.0
    NumberAnimation on openProgress {
        running: true
        from: 0.0; to: 1.0
        duration: 180
        easing.type: Easing.OutCubic
    }

    // Whether a media action can run now (dims the slots that cannot).
    function verbEnabled(verb) {
        if (!root.media || !verb)
            return true;
        switch (verb) {
        case "next": return Media.available && Media.canGoNext;
        case "previous": return Media.available && Media.canGoPrevious;
        case "forward":
        case "rewind": return Media.available && Media.canSeek;
        case "play-pause":
        case "raise": return Media.available;
        default: return Volume.available; // volume-up / volume-down / mute
        }
    }

    // A point on the gauge circle at a clock angle (degrees from 12 o'clock).
    function gaugePoint(deg) {
        const rad = deg * Math.PI / 180;
        return Qt.point(root.cx + root.gaugeRadius * Math.sin(rad),
                        root.cy - root.gaugeRadius * Math.cos(rad));
    }

    // Soft dim backdrop so the menu reads on any wallpaper. Clicking outside the
    // ring still cancels when it is hidden ([radial] backdrop = false).
    Rectangle {
        anchors.fill: parent
        visible: showBackdrop
        color: Qt.rgba(0, 0, 0, 0.28 * root.openProgress)
    }

    // [radial] opacity drives the fill alpha of the wedges and hub (1.0 = solid);
    // icons/labels follow it only when [radial] icons_follow_opacity is on.
    readonly property real contentOpacity: iconsFollowOpacity ? ringOpacity : 1.0

    // The whole ring scales/fades in. It sits above the pointer tracker so the
    // media ring's pills get their clicks; everything else in it lets the
    // pointer through to the tracker.
    Item {
        id: ring
        z: 1
        anchors.fill: parent
        opacity: root.openProgress
        scale: 0.85 + 0.15 * root.openProgress
        transformOrigin: Item.Center
        // Draw the ring through one multisampled layer. Qt Quick Shapes fill
        // each wedge as triangles; without multisampling, pixels along their
        // shared edges can be missed and show the background as dark specks,
        // and the outlines are jagged.
        layer.enabled: true
        layer.samples: 4
        layer.smooth: true

        // --- segments -----------------------------------------------------
        Repeater {
            id: rep
            model: Radial.segments
            delegate: Segment {
                required property int index
                required property var modelData

                centerX: root.cx
                centerY: root.cy
                innerRadius: root.innerRadius
                outerRadius: root.outerRadius
                // Evenly spaced; segment 0 centered at 12 o'clock. Qt angles
                // are 0 deg = 3 o'clock, CW positive in screen space, so we
                // rotate by -90 and gap slightly for separation.
                property real n: rep.count
                // No gap for a ring's only slot: it is the whole ring.
                property real gap: n > 1 ? 3 : 0
                startAngle: (-90 - (360 / n) / 2) + index * (360 / n) + gap / 2
                sweep: (360 / n) - gap
                // Play/Pause and Mute say what a click will do now.
                label: !root.media ? modelData.label
                       : modelData.verb === "mute" && Volume.muted ? "Unmute"
                       : modelData.verb === "play-pause"
                         ? (Media.playing ? "Pause" : "Play")
                       : modelData.label
                iconName: root.media && modelData.verb === "play-pause"
                          ? (Media.playing ? "media-playback-pause"
                                           : "media-playback-start")
                          : modelData.icon
                highlighted: Radial.highlightedIndex === index
                s: root.s
                group: modelData.group === true
                submenu: modelData.submenu === true
                current: modelData.current === true
                open: Radial.expandedIndex === index
                fillAlpha: ringOpacity
                // Dimmed: a media action with nothing to act on, a minimized
                // window.
                contentOpacity: root.contentOpacity
                                * (root.verbEnabled(modelData.verb) ? 1.0 : 0.4)
                                * (modelData.minimized === true ? 0.55 : 1.0)
            }
        }

        // --- an open group's fan ---------------------------------------------
        Item {
            id: fan
            anchors.fill: parent
            visible: root.fanOpen
            // Grows out of the ring when a group opens.
            property real progress: 0
            NumberAnimation {
                id: fanIn
                target: fan; property: "progress"
                from: 0; to: 1; duration: 170
                easing.type: Easing.OutCubic
            }
            Connections {
                target: Radial
                function onExpansionChanged() {
                    if (Radial.expandedIndex >= 0)
                        fanIn.restart();
                }
            }

            Repeater {
                model: Radial.childSegments
                delegate: Segment {
                    required property int index
                    required property var modelData

                    centerX: root.cx
                    centerY: root.cy
                    // Icon and label a little inward, clear of the sub-ring
                    // chevron by the outer edge of these shallower wedges.
                    contentInset: 8 * root.s
                    innerRadius: root.fanInner - (1 - fan.progress) * 30 * root.s
                    outerRadius: root.fanOuter - (1 - fan.progress) * 90 * root.s
                    s: root.s
                    property real gap: 3
                    startAngle: root.fanStart + index * root.fanStep - 90 + gap / 2
                    sweep: root.fanStep - gap
                    label: modelData.label
                    iconName: modelData.icon
                    submenu: modelData.submenu === true
                    current: modelData.current === true
                    highlighted: Radial.childHighlightedIndex === index
                    fillAlpha: Math.max(ringOpacity, 0.9)
                    contentOpacity: root.contentOpacity
                                    * (modelData.minimized === true ? 0.55 : 1.0)
                    opacity: fan.progress
                }
            }
        }

        // --- center hub ---------------------------------------------------
        Rectangle {
            id: hub
            width: root.innerRadius * 2 - 12 * root.s
            height: width
            radius: width / 2
            x: root.cx - width / 2
            y: root.cy - height / 2
            color: Radial.centerHighlighted
                   ? Qt.rgba(0.20, 0.55, 0.95, Math.max(ringOpacity, 0.85))
                   : Qt.rgba(0.10, 0.11, 0.16, ringOpacity)
            border.color: Qt.rgba(1, 1, 1, Radial.centerHighlighted ? 0.85 : 0.25 * ringOpacity)
            border.width: Radial.centerHighlighted ? 2.5 : 1.0
            Behavior on color { ColorAnimation { duration: 120 } }

            // A media ring's play/pause hub shows the cover, clipped to the
            // circle (not a Back hub).
            Canvas {
                id: cover
                anchors.fill: parent
                readonly property bool wanted: root.media
                                               && Radial.centerVerb === "play-pause"
                visible: wanted && hasArt
                property string src: wanted && Media.available ? Media.artUrl : ""
                property bool hasArt: false
                onSrcChanged: {
                    hasArt = false;
                    if (src.length && isImageLoaded(src))
                        hasArt = true;
                    else if (src.length)
                        loadImage(src);
                    requestPaint();
                }
                onImageLoaded: {
                    if (src.length && isImageLoaded(src)) {
                        hasArt = true;
                        requestPaint();
                    }
                }
                onPaint: {
                    const ctx = getContext("2d");
                    ctx.reset();
                    if (!hasArt)
                        return;
                    ctx.save();
                    ctx.beginPath();
                    ctx.arc(width / 2, height / 2, width / 2, 0, 2 * Math.PI);
                    ctx.closePath();
                    ctx.clip();
                    ctx.drawImage(src, 0, 0, width, height);
                    ctx.restore();
                }
            }
            // Veil over the cover so the play/pause glyph reads; blue when
            // the hub is the target.
            Rectangle {
                anchors.fill: parent
                radius: width / 2
                visible: cover.visible
                color: Radial.centerHighlighted ? Qt.rgba(0.20, 0.55, 0.95, 0.55)
                                                : Qt.rgba(0, 0, 0, 0.45)
                border.color: hub.border.color
                border.width: hub.border.width
            }

            Column {
                anchors.centerIn: parent
                spacing: 3 * root.s
                opacity: root.contentOpacity
                readonly property bool playPause: root.media
                                                  && Radial.centerVerb === "play-pause"
                Image {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 44 * root.s; height: width
                    fillMode: Image.PreserveAspectFit
                    source: parent.playPause
                            ? ("image://theme/" + (Media.playing ? "media-playback-pause"
                                                                 : "media-playback-start"))
                            : (Radial.centerIcon.length
                               ? ("image://theme/" + Radial.centerIcon) : "")
                    visible: status === Image.Ready
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: root.innerRadius * 2 - 24 * root.s
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    text: parent.playPause ? (Media.playing ? "Pause" : "Play")
                                           : Radial.centerLabel
                    color: "white"
                    font.pixelSize: 13 * root.s
                    font.bold: true
                }
            }
        }

        // --- media ring: volume gauge ----------------------------------------
        Shape {
            anchors.fill: parent
            visible: root.showGauge
            ShapePath { // groove
                fillColor: "transparent"
                strokeColor: Qt.rgba(0.10, 0.11, 0.16, Math.max(ringOpacity, 0.7))
                strokeWidth: 12 * root.s
                capStyle: ShapePath.RoundCap
                PathAngleArc {
                    centerX: root.cx; centerY: root.cy
                    radiusX: root.gaugeRadius; radiusY: root.gaugeRadius
                    startAngle: root.gaugeStart - 90
                    sweepAngle: root.gaugeSweep
                }
            }
            ShapePath { // level
                fillColor: "transparent"
                strokeColor: Volume.muted ? Qt.rgba(1, 1, 1, 0.35) : root.accent
                strokeWidth: 6 * root.s
                capStyle: ShapePath.RoundCap
                PathAngleArc {
                    centerX: root.cx; centerY: root.cy
                    radiusX: root.gaugeRadius; radiusY: root.gaugeRadius
                    startAngle: root.gaugeStart - 90
                    sweepAngle: Math.max(0.5, root.gaugeSweep * root.volumeFrac)
                }
            }
        }
        Rectangle { // knob at the level's end
            visible: root.showGauge
            width: 14 * root.s; height: width; radius: width / 2
            readonly property point at: root.gaugePoint(
                root.gaugeStart + root.gaugeSweep * root.volumeFrac)
            x: at.x - width / 2
            y: at.y - height / 2
            color: "white"
            border.color: Qt.rgba(0, 0, 0, 0.35)
        }

        // --- media ring: level (click to mute) --------------------------------
        Rectangle {
            id: levelPill
            visible: root.showGauge
            z: 2
            width: levelRow.implicitWidth + 20 * root.s
            height: 28 * root.s
            radius: height / 2
            x: root.cx - width / 2
            y: root.cy + root.gaugeRadius - height / 2
            color: root.panelColor
            border.color: Qt.rgba(1, 1, 1, levelTap.containsMouse ? 0.5 : 0.15)
            Row {
                id: levelRow
                anchors.centerIn: parent
                spacing: 6 * root.s
                Image {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 18 * root.s; height: width
                    source: "image://theme/" + (Volume.muted || Volume.percent === 0
                        ? "audio-volume-muted"
                        : Volume.percent < 34 ? "audio-volume-low"
                        : Volume.percent < 67 ? "audio-volume-medium"
                        : "audio-volume-high")
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: Volume.muted ? "Muted" : Volume.percent + "%"
                    color: "white"
                    font.pixelSize: 13 * root.s
                    font.bold: true
                }
            }
            MouseArea {
                id: levelTap
                anchors.fill: parent
                hoverEnabled: true
                onClicked: Radial.runMediaAction("mute")
            }
        }

        // --- media ring: the playing track (click to show the player) ---------
        Rectangle {
            id: trackPill
            visible: root.media
            z: 2
            width: Math.min(trackRow.implicitWidth + 28 * root.s, root.width - 40 * root.s)
            height: 32 * root.s
            radius: height / 2
            x: root.cx - width / 2
            y: root.cy - root.gaugeRadius - 24 * root.s - height / 2
            color: root.panelColor
            border.color: Qt.rgba(1, 1, 1, trackTap.containsMouse && Media.available
                                           ? 0.5 : 0.15)
            Row {
                id: trackRow
                anchors.centerIn: parent
                spacing: 8 * root.s
                // The cover, or the player's icon when there is none.
                Item {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 24 * root.s; height: width
                    visible: Media.available
                    Image {
                        id: thumb
                        anchors.fill: parent
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        cache: false
                        sourceSize: Qt.size(48, 48)
                        source: Media.available ? Media.artUrl : ""
                        visible: status === Image.Ready
                    }
                    Image {
                        anchors.centerIn: parent
                        width: 18 * root.s; height: width
                        source: Media.available ? "image://theme/" + Media.playerIcon : ""
                        visible: thumb.status !== Image.Ready
                    }
                }
                Text {
                    id: trackText
                    anchors.verticalCenter: parent.verticalCenter
                    // Grow with the text, up to what the pill allows.
                    width: Math.min(implicitWidth, root.width - 96 * root.s)
                    elide: Text.ElideRight
                    text: !Media.available ? "Nothing playing"
                          : (Media.title.length ? Media.title : "Unknown title")
                            + (Media.artist.length ? "  ·  " + Media.artist : "")
                    color: Media.available ? "white" : Qt.rgba(1, 1, 1, 0.7)
                    font.pixelSize: 14 * root.s
                    font.bold: Media.available
                }
            }
            MouseArea {
                id: trackTap
                anchors.fill: parent
                hoverEnabled: true
                enabled: Media.available
                onClicked: Radial.runMediaAction("raise")
            }
        }
    }

    // An empty Window switcher: say why there is nothing to pick.
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.cy + root.innerRadius + 18 * root.s
        visible: Radial.windowsMode && Radial.segments.length === 0
        opacity: root.openProgress * 0.9
        text: "No windows on this screen"
        color: "white"
        font.pixelSize: 14 * root.s
    }

    // Flick-mode hint: shown only when the ring is steered by a thumb-slide.
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        // Just below the ring (below the level in a media ring).
        y: root.cy + (root.media ? root.gaugeRadius + 22 * root.s
                                 : root.outerRadius + 14 * root.s)
        visible: Radial.flickMode
        opacity: root.openProgress * 0.9
        text: "slide to aim · release to pick"
        color: "white"
        font.pixelSize: 13 * root.s
        style: Text.Outline
        styleColor: Qt.rgba(0, 0, 0, 0.65)
    }

    // --- pointer tracking -------------------------------------------------
    MouseArea {
        id: tracker
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton

        // Dragging along the volume gauge (a media ring only).
        property bool draggingVolume: false
        // Wheel travel not yet turned into a step (120 = one notch).
        property real wheelY: 0
        property real wheelX: 0

        function polar(px, py) {
            const dx = px - root.cx;
            const dy = py - root.cy;
            // Angle measured CW from 12 o'clock, in [0,360).
            let deg = Math.atan2(dx, -dy) * 180 / Math.PI;
            if (deg < 0) deg += 360;
            return { deg: deg, radius: Math.sqrt(dx * dx + dy * dy) };
        }

        function onGauge(p) {
            return root.showGauge && Math.abs(p.radius - root.gaugeRadius) <= 16 * root.s;
        }

        // The volume at a gauge angle; the gap snaps to the nearer end.
        function volumeAt(deg) {
            let rel = deg - root.gaugeStart;
            if (rel < 0) rel += 360;
            if (rel > root.gaugeSweep)
                return rel > (root.gaugeSweep + 360) / 2 ? 0 : 100;
            return Math.round(rel / root.gaugeSweep * 100);
        }

        // The slot of an open group's fan under a point, or -1.
        function fanIndex(p) {
            if (!root.fanOpen || p.radius < root.fanInner - 6 * root.s
                || p.radius > root.fanOuter + 24 * root.s)
                return -1;
            const rel = ((p.deg - root.fanStart) % 360 + 360) % 360;
            if (rel >= root.fanCount * root.fanStep)
                return -1;
            return Math.min(root.fanCount - 1, Math.floor(rel / root.fanStep));
        }

        function feed(px, py) {
            const p = polar(px, py);
            const child = fanIndex(p);
            if (child >= 0)
                Radial.highlightChild(child);
            else if (onGauge(p))
                Radial.clearHighlight(); // a click here sets the volume
            else
                Radial.highlightFromAngle(p.deg, p.radius, root.deadZone);
        }

        onPressed: (mouse) => {
            const p = polar(mouse.x, mouse.y);
            if (mouse.button === Qt.LeftButton && onGauge(p)) {
                draggingVolume = true;
                Radial.clearHighlight();
                Volume.setPercent(volumeAt(p.deg));
            }
        }

        onPositionChanged: (mouse) => {
            if (draggingVolume) {
                Volume.setPercent(volumeAt(polar(mouse.x, mouse.y).deg));
                return;
            }
            feed(mouse.x, mouse.y);
        }

        onReleased: (mouse) => {
            if (draggingVolume) {
                draggingVolume = false;
                return;
            }
            if (mouse.button === Qt.RightButton) {
                Radial.back();
                return;
            }
            // Middle-click: close the window under the pointer (a Window
            // switcher, in the ring or in a fan), then highlight what is
            // under the pointer now.
            if (mouse.button === Qt.MiddleButton) {
                feed(mouse.x, mouse.y);
                Radial.closeHighlighted();
                feed(mouse.x, mouse.y);
                return;
            }
            // A click on an open group's fan picks from it. A click outside
            // the ring folds an open fan first, and otherwise cancels; any
            // other click commits the highlight.
            const p = polar(mouse.x, mouse.y);
            if (fanIndex(p) >= 0) {
                Radial.highlightChild(fanIndex(p));
                Radial.commit();
            } else if (p.radius > (root.media ? root.gaugeRadius : root.outerRadius)
                                  + 20 * root.s) {
                if (root.fanOpen)
                    Radial.collapse();
                else
                    Radial.cancel();
            } else {
                Radial.commit();
            }
        }

        // In a media ring the wheel sets the volume and the thumb wheel seeks.
        onWheel: (wheel) => {
            if (!root.media) {
                wheel.accepted = false;
                return;
            }
            wheelY += wheel.angleDelta.y;
            wheelX += wheel.angleDelta.x;
            while (wheelY >= 120) { Volume.stepBy(5); wheelY -= 120; }
            while (wheelY <= -120) { Volume.stepBy(-5); wheelY += 120; }
            // Positive x is a scroll to the left: seek back.
            while (wheelX >= 120) { Media.seekBy(-5000000); wheelX -= 120; }
            while (wheelX <= -120) { Media.seekBy(5000000); wheelX += 120; }
        }
    }

    // --- keyboard ---------------------------------------------------------
    Keys.onPressed: (event) => {
        switch (event.key) {
        case Qt.Key_Escape:
            Radial.cancel();
            event.accepted = true;
            break;
        case Qt.Key_Backspace:
            Radial.back();
            event.accepted = true;
            break;
        case Qt.Key_Return:
        case Qt.Key_Enter:
        case Qt.Key_Space:
            Radial.commit();
            event.accepted = true;
            break;
        case Qt.Key_Right:
        case Qt.Key_Down:
        case Qt.Key_Tab:
            Radial.highlightNext();
            event.accepted = true;
            break;
        case Qt.Key_Left:
        case Qt.Key_Up:
        case Qt.Key_Backtab:
            Radial.highlightPrev();
            event.accepted = true;
            break;
        }
    }
}
