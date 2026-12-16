"""Qt Quick player. Album art stays local and the renderer never opens network URLs."""
import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, QTimer, QSize, QRectF
from PySide6.QtGui import QImage, QImageReader, QColor, QPainter, QPainterPath
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtQuickWidgets import QQuickWidget

from language import TEXT
from ap2.connections.spectrum import open_meter, read_meter

SIDE = 664  # 332 logical pixels at up to 200% display scaling.
SILENCE = [0.] * 7


def rounded(image):
    tile = QImage(SIDE, SIDE, QImage.Format.Format_ARGB32_Premultiplied)
    tile.fill(Qt.GlobalColor.transparent)
    with QPainter(tile) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(tile.rect()), 35, 35)
        p.setClipPath(clip)
        w, h = image.width(), image.height()
        s = min(w, h)
        p.drawImage(QRectF(tile.rect()), image, QRectF((w-s)/2, (h-s)/2, s, s))
    return tile


def palette(image):
    """Find the dominant hue without averaging opposite colors into gray."""
    small = image.scaled(32, 32, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    buckets = [[0., 0., 0., 0.] for _ in range(25)]
    for y in range(32):
        for x in range(32):
            color = small.pixelColor(x, y)
            sat, val = color.hsvSaturationF(), color.valueF()
            neutral = sat < .13 or val < .10
            index = 24 if neutral else round(color.hsvHueF()*24) % 24
            # Near-black and white margins should not overwhelm the cover.
            weight = color.alphaF() * (.10 if neutral else (.45 + .55*sat)*(.55 + .45*val))
            for i, value in enumerate((1., color.redF(), color.greenF(), color.blueF())):
                buckets[index][i] += value * weight
    # Neighbouring hues vote together, including reds across 0 degrees.
    scores = [buckets[i][0] + .65*(buckets[(i-1)%24][0] + buckets[(i+1)%24][0])
              for i in range(24)] + [buckets[24][0]]
    winner = scores.index(max(scores))
    if winner == 24:
        return '#535355', '#252527'
    group = [buckets[i%24] for i in (winner-1, winner, winner+1)]
    total, r, g, b = [sum(column) for column in zip(*group)]
    tone = QColor.fromRgbF(r/total, g/total, b/total)
    hue = max(0., tone.hsvHueF())
    saturation = min(.82, tone.hsvSaturationF()*.9)
    # Limit brightness to preserve the contrast of the white labels.
    return (QColor.fromHsvF(hue, saturation, .43 + .1*tone.valueF()).name(),
            QColor.fromHsvF(hue, saturation*.80, .22 + .05*tone.valueF()).name())


class Artwork(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        black = QImage(SIDE, SIDE, QImage.Format.Format_RGB32)
        black.fill(Qt.GlobalColor.black)
        self.placeholder = rounded(black)
        self.image = self.placeholder

    def requestImage(self, ident, size, requested):
        image = self.image
        size.setWidth(image.width())
        size.setHeight(image.height())
        return image


class Player(QQuickWidget):
    def __init__(self, window, memory=None):
        super().__init__(window)
        self.setMouseTracking(True)
        self.setClearColor(Qt.GlobalColor.transparent)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.art = Artwork()
        self.engine().addImageProvider("album", self.art)
        self.rootContext().setContextProperty("i18n", TEXT)
        self.rootContext().setContextProperty("appTitle", window.windowTitle())
        self.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name("ui") / "Main.qml")))
        self.panel = self.rootObject()
        if self.panel is None:
            raise RuntimeError(' '.join(e.toString() for e in self.errors()))
        self.panel.dismiss.connect(window.close)
        self.panel.renameRequested.connect(window.edit_name)
        self.panel.dragRequested.connect(lambda: window.windowHandle().startSystemMove())
        self.panel.setProperty("receiverName", window.name)
        self.notice = window.audio_notice
        self.memory = memory
        if memory is None:
            try:
                self.memory = open_meter(self.notice, create=True)
            except OSError:
                self.memory = None
        self.poll = QTimer(self, interval=40)
        self.poll.timeout.connect(self.read_bands)
        self.previous = SILENCE
        self.revision = 0
        self.current = ''
        self.cover_delay = QTimer(self, singleShot=True, interval=320)
        self.cover_delay.timeout.connect(lambda: self.set_cover(""))
        self.panel.detailsChanged.connect(lambda: self.set_meter(window.isVisible()))
        self.panel.playingChanged.connect(lambda: self.set_meter(window.isVisible()))

    def set_meter(self, visible):
        enabled = visible and not self.panel.property("details")
        self.panel.setProperty("panelActive", enabled)
        if self.memory is None:
            return
        self.memory.buf[15] = int(enabled)
        if enabled and self.panel.property("playing"):
            self.poll.start()
        else:
            self.poll.stop()
            self.update_levels(SILENCE)

    def read_bands(self):
        self.update_levels(read_meter(self.memory))

    def update_levels(self, values):
        if self.previous != values:
            self.previous = values
            self.panel.setProperty('levels', values)

    def clean(self):
        self.set_meter(False)
        if self.memory is not None:
            self.memory.close()
            self.memory.unlink()
            self.memory = None
        for path in (self.notice, Path(str(self.notice)+'.tmp'),
                     *self.notice.parent.glob(self.notice.name+'.cover-*')):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def reset(self):
        self.panel.setProperty("songTitle", "")
        self.panel.setProperty("artist", "")
        self.set_cover("")
        self.update_levels(SILENCE)

    def metadata(self, raw):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return
        if not isinstance(data, dict):
            return
        for key, field in (('title','songTitle'), ('artist','artist')):
            if isinstance(data.get(key), str):
                self.panel.setProperty(field, ' '.join(data[key].split())[:512])
        if isinstance(data.get("artwork"), str):
            if self.current and not data["artwork"] and data.get("title"):
                self.cover_delay.start()  # The next image may follow in a second packet.
            else:
                self.set_cover(data["artwork"])

    def set_cover(self, filename):
        self.cover_delay.stop()
        if filename == self.current:
            return
        image = QImage()
        if filename:
            path = Path(filename)
            if (path.parent != self.notice.parent or
                    not path.name.startswith(self.notice.name + '.cover-') or
                    path.suffix.lower() not in ('.jpg', '.jpeg', '.png')):
                return
            reader = QImageReader(str(path))
            size = reader.size()
            if 0 < size.width() <= 8192 and 0 < size.height() <= 8192 and size.width()*size.height() <= 25000000:
                reader.setAutoTransform(True)
                reader.setScaledSize(size.scaled(QSize(SIDE, SIDE), Qt.AspectRatioMode.KeepAspectRatio))
                image = reader.read()
        if image.isNull():
            self.current = ''
            self.art.image = self.art.placeholder
            colors = ('#4a4a4d', '#242426')
        else:
            self.current = filename
            self.art.image = rounded(image)
            colors = palette(image)
        self.panel.setProperty("hasCover", bool(self.current))
        self.panel.setProperty("sky", QColor(colors[0]))
        self.panel.setProperty("baseTone", QColor(colors[1]))
        self.revision += 1
        self.panel.setProperty("revision", self.revision)
