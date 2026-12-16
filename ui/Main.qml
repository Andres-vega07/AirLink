import QtQuick
import "Wave.js" as Wave

Item {
    id: root
    width: 376
    height: 486
    focus: true
    signal dismiss()
    signal renameRequested()
    signal dragRequested()
    property string receiverName
    property string statusText: "Iniciando…"
    property string hint: "Conectando con la red local…"
    property string inputText: "—"
    property string outputText: "—"
    property string speaker: "—"
    property string songTitle
    property string artist
    property var levels: [0,0,0,0,0,0,0]
    property int revision: 0
    property bool hasCover: false
    property color sky: "#4a4a4d"
    property color baseTone: "#242426"
    readonly property color songTone: Qt.darker(baseTone, 1.13)
    property bool panelActive: false
    property bool details: false
    readonly property bool playing: statusText === "Reproduciendo"
    readonly property bool idle: statusText === "Disponible en AirPlay"
    readonly property int gutter: 22
    Behavior on sky { ColorAnimation { duration: 650; easing.type: Easing.InOutCubic } }
    Behavior on baseTone { ColorAnimation { duration: 700; easing.type: Easing.InOutCubic } }
    Keys.onEscapePressed: details ? details = false : dismiss()

    component Label: Text {
        font.family: "Segoe UI"
        font.pixelSize: 14
        renderType: Text.NativeRendering
        color: "white"
        textFormat: Text.PlainText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    component TrackLabel: Label {
        id: line
        Behavior on text {
            enabled: root.panelActive
            SequentialAnimation {
                NumberAnimation { target: line; property: "opacity"; to: 0; duration: 80 }
                PropertyAction {}
                NumberAnimation { target: line; property: "opacity"; to: 1; duration: 150; easing.type: Easing.OutQuad }
            }
        }
    }
    component Action: Rectangle {
        id: button
        property string glyph
        property string description
        signal triggered()
        width: 32; height: 32
        radius: 16
        color: touch.pressed ? "#44ffffff" : hover.hovered || activeFocus ? "#24ffffff" : "transparent"
        scale: touch.pressed ? .9 : hover.hovered ? 1.07 : 1
        Behavior on scale { NumberAnimation { duration: 110; easing.type: Easing.OutQuad } }
        Behavior on color { ColorAnimation { duration: 100 } }
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: description
        Accessible.onPressAction: triggered()
        Keys.onSpacePressed: triggered()
        Keys.onReturnPressed: triggered()
        HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
        TapHandler { id: touch; onTapped: button.triggered() }
        Label {
            anchors.centerIn: parent
            text: button.glyph
            font.family: "Segoe MDL2 Assets"; font.pixelSize: 15
        }
    }
    Rectangle {
        anchors.fill: parent
        radius: 27
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.alpha(root.sky, .97) }
            GradientStop { position: .56; color: Qt.alpha(Qt.lighter(root.baseTone, 1.42), .975) }
            GradientStop { position: .87; color: Qt.alpha(root.songTone, .99) }
            GradientStop { position: 1; color: Qt.darker(root.baseTone, 1.52) }
        }
        border.width: 1
        border.color: "#43ffffff"
    }

    Item {
        id: head
        x: root.gutter; y: 10
        width: parent.width - 2*x; height: 36
        Item {
            width: parent.width - 72; height: parent.height
            DragHandler { target: null; onActiveChanged: if (active) root.dragRequested() }
            Image {
                anchors.verticalCenter: parent.verticalCenter
                width: 32; height: 32
                source: "logo-white.png"
                sourceSize: Qt.size(64, 64)
                smooth: true
            }
            Label {
                x: 40; height: parent.height; width: parent.width - x
                font.weight: Font.DemiBold
                text: root.details ? "Detalles de audio" : root.receiverName
            }
        }
        Action {
            anchors.right: closeIcon.left; anchors.rightMargin: 3
            anchors.verticalCenter: parent.verticalCenter
            glyph: root.details ? "\uE72B" : "\uE712"
            description: root.details ? "Volver a la carátula" : "Ver detalles de audio"
            onTriggered: root.details = !root.details
        }
        Action {
            id: closeIcon; x: parent.width - 28
            anchors.verticalCenter: parent.verticalCenter
            glyph: "\uE711"; description: "Ocultar en la bandeja"
            onTriggered: root.dismiss()
        }
    }

    Item {
        id: front
        anchors.fill: parent
        opacity: root.details ? 0 : 1
        visible: opacity > 0
        enabled: !root.details
        scale: root.details ? .95 : 1
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        Item {
            id: album
            x: root.gutter; y: 56
            width: parent.width - 2*x; height: width
            Repeater {
                model: 5
                Rectangle {
                    required property int index
                    x: -index*1.5; y: 6-index*1.5
                    width: album.width+3*index; height: album.height+3*index
                    color: "#0d000000"; radius: 18+index*1.5
                }
            }
            Repeater {
                model: 2
                Image {
                    required property int index
                    property bool selected: root.revision % 2 === index
                    anchors.fill: parent
                    smooth: true; cache: false
                    function refresh() {
                        if (selected) source = "image://album/" + root.revision
                    }
                    Component.onCompleted: refresh()
                    onSelectedChanged: refresh()
                    opacity: selected ? 1 : 0
                    onOpacityChanged: if (!selected && opacity === 0) source = ""
                    Behavior on opacity {
                        NumberAnimation { duration: 460; easing.type: Easing.InOutSine }
                    }
                }
            }
            Item {
                id: wave
                x: 2; width: parent.width - 4; height: 184
                anchors.verticalCenter: parent.verticalCenter
                clip: true
                opacity: root.hasCover ? 0 : 1
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: 300 } }
                readonly property bool moving: root.panelActive && !root.hasCover && root.idle
                Canvas {
                    id: ribbon
                    objectName: "idleWave"
                    anchors.fill: parent
                    property real seconds: 0
                    property double previous: 0
                    antialiasing: true
                    onPaint: {
                        const ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)
                        ctx.beginPath()
                        // A quadratic spline only needs 96 samples, regardless of screen DPI.
                        let lastX = 0, lastY = 10 + Wave.heightAt(0, seconds)
                        ctx.moveTo(lastX, lastY)
                        for (let i = 1; i <= 96; ++i) {
                            const x = width*i/96
                            const y = 10 + Wave.heightAt(i/96, seconds)
                            ctx.quadraticCurveTo(lastX, lastY, (x+lastX)/2, (y+lastY)/2)
                            lastX = x
                            lastY = y
                        }
                        ctx.lineTo(lastX, lastY)
                        ctx.lineWidth = 2.2
                        ctx.strokeStyle = "white"
                        ctx.stroke()
                    }
                    Timer {
                        interval: 33; repeat: true
                        running: wave.moving
                        onRunningChanged: ribbon.previous = 0
                        onTriggered: {
                            const now = Date.now()
                            if (ribbon.previous > 0)
                                ribbon.seconds += Math.max(0, Math.min(80, now - ribbon.previous))/1000
                            ribbon.previous = now
                            ribbon.requestPaint()
                        }
                    }
                }
                Rectangle {
                    anchors.fill: parent
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: "black" }
                        GradientStop { position: .04; color: "black" }
                        GradientStop { position: .14; color: "#00000000" }
                        GradientStop { position: .86; color: "#00000000" }
                        GradientStop { position: .96; color: "black" }
                        GradientStop { position: 1; color: "black" }
                    }
                }
            }
            Rectangle {
                anchors.fill: parent; radius: 17.5
                color: "transparent"; border.color: "#23ffffff"
            }
        }
        Item {
            id: song
            x: root.gutter; y: album.y + album.height + 20
            width: album.width; height: 56
            Item {
                id: marquee
                clip: true
                width: bars.visible ? parent.width - 56 : parent.width
                height: 29
                TrackLabel {
                    id: title
                    text: root.songTitle || (root.playing ? "Audio de AirPlay" : root.statusText)
                    font.pixelSize: 21; font.weight: Font.DemiBold
                    height: parent.height
                    onTextChanged: { scroll.stop(); x = 0; if (scroll.needed) scroll.restart() }
                }
                SequentialAnimation {
                    id: scroll
                    property bool needed: title.width > marquee.width + 2 && root.panelActive
                    running: needed
                    onNeededChanged: { if (needed) restart(); else { stop(); title.x=0 } }
                    loops: Animation.Infinite
                    PauseAnimation { duration: 1600 }
                    NumberAnimation { target: title; property: "x"; to: Math.min(0, marquee.width-title.width); duration: Math.max(1000,(title.width-marquee.width)*32) }
                    PauseAnimation { duration: 1300 }
                    NumberAnimation { target: title; property: "x"; to: 0; duration: 460; easing.type: Easing.InOutQuad }
                }
            }
            TrackLabel {
                y: 31; height: 23; width: marquee.width
                text: root.artist || (root.playing ? "Reproduciendo desde AirPlay" :
                      root.idle ? "Elige este PC en tu iPhone" : root.hint)
                color: "#c4ffffff"; font.pixelSize: 16
            }
            // Fade the edge of a long song title as it travels under the meter.
            Rectangle {
                x: marquee.width - width; width: 16; height: 30
                visible: title.x + title.width > marquee.width + 1
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: Qt.alpha(root.songTone, 0) }
                    GradientStop { position: 1; color: root.songTone }
                }
            }
            Row {
                id: bars
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 38; spacing: 3
                opacity: root.playing ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: 175 } }
                Repeater {
                    model: 7
                    Rectangle {
                        required property int index
                        anchors.verticalCenter: parent.verticalCenter
                        width: 3.5; radius: 2; color: "#ebffffff"
                        height: 4 + 32 * (root.levels[index] || 0)
                        Behavior on height { NumberAnimation { duration: 68; easing.type: Easing.OutQuad } }
                    }
                }
            }
        }
    }
    Item {
        id: back
        x: root.gutter; y: 60
        width: parent.width - 2*x; height: parent.height-y-18
        opacity: root.details ? 1 : 0
        visible: opacity > 0
        enabled: root.details
        Behavior on opacity { NumberAnimation { duration: 200 } }
        readonly property int rowHeight: 62
        readonly property var fields: [
            ["Nombre en AirPlay", root.receiverName, "Así aparece tu PC en el iPhone. El lápiz cambia solo el nombre de AirPlay."],
            ["Estado", root.statusText, "Cuando esté disponible, elige este PC en la salida de audio del iPhone."],
            ["Entrada AirPlay", root.inputText, "Formato que envía el iPhone. ALAC comprime sin pérdida y AAC con pérdida."],
            ["Salida a Windows", root.outputText, "PCM es el audio sin comprimir que la aplicación entrega a Windows. Windows puede ajustar el formato de salida."],
            ["Parlante en uso", root.speaker, "Para cambiar de parlante, selecciona otra salida de sonido en Windows."]
        ]
        readonly property int activeRow: root.details && pointer.containsMouse
                                         ? Math.floor(pointer.mouseY / rowHeight) : -1
        Column {
            width: parent.width
            Repeater {
                model: back.fields.length
                Item {
                    id: field
                    required property int index
                    readonly property var entry: back.fields[index]
                    width: back.width; height: back.rowHeight
                    Rectangle {
                        x: -8; y: 2; width: parent.width+16; height: parent.height-5
                        color: "#10ffffff"; radius: 10
                        opacity: back.activeRow === field.index ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: 100 } }
                    }
                    Label { text: field.entry[0]; color: "#baffffff"; font.pixelSize: 13; y: 6 }
                    Label { text: field.entry[1]; font.pixelSize: 15; font.weight: Font.DemiBold; y: 26; width: parent.width - (field.index===0 ? 36 : 0) }
                    Action {
                        visible: field.index === 0
                        x: parent.width-width; y: 10
                        glyph: "\uE70F"; description: "Editar nombre"
                        onTriggered: root.renameRequested()
                    }
                    Rectangle { width: parent.width; height: 1; color: "#20ffffff"; anchors.bottom: parent.bottom }
                }
            }
        }
        MouseArea {
            id: pointer
            x: -8; width: parent.width+16; height: back.fields.length*back.rowHeight
            hoverEnabled: true
            acceptedButtons: Qt.NoButton
        }
        Label {
            id: help
            objectName: "description"
            y: pointer.height+13; width: parent.width
            font.pixelSize: 14; wrapMode: Text.WordWrap; maximumLineCount: 4; color: "#daffffff"
            readonly property string nextText: back.activeRow >= 0 && back.activeRow < back.fields.length
                                                ? back.fields[back.activeRow][2] : root.hint
            onNextTextChanged: changeHelp.restart()
            SequentialAnimation {
                id: changeHelp
                NumberAnimation { target: help; property: "opacity"; to: 0; duration: 45 }
                ScriptAction { script: help.text = help.nextText }
                NumberAnimation { target: help; property: "opacity"; to: 1; duration: 55 }
            }
        }
        Label {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            font.pixelSize: 12
            color: "#99ffffff"
            text: "OpenAirPlay · v4.2"
            visible: help.height < 62
        }
    }
}
