import os
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint, Qt, QObject, QEvent, QPointF, QSize

from receiver_ui import ReceiverWindow, dismiss_tray_popup, tray_popup, is_overflow_button
from player_ui import palette
from language import TEXT, load_translations


class TestPlayer(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_only_tray_overflow(self):
        if os.name != 'nt':
            self.skipTest("Windows only")
        with patch("ctypes.WinDLL") as lib:
            user = lib.return_value
            user.FindWindowW.return_value = 63
            user.IsWindowVisible.return_value = 0
            self.assertIsNone(tray_popup())
            user.IsWindowVisible.return_value = 1
            self.assertEqual(tray_popup(), 63)
            icon = Mock(CurrentAutomationId="SystemTrayIcon", CurrentName="Mostrar iconos ocultos")
            self.assertTrue(is_overflow_button(icon))
            icon.CurrentName = "Volumen"
            self.assertFalse(is_overflow_button(icon))
            window = Mock(closing=False)
            with patch("receiver_ui.threading.Thread") as thread:
                dismiss_tray_popup(window, None)
                dismiss_tray_popup(window, 62)
                thread.assert_not_called()
                dismiss_tray_popup(window, 63)
                thread.return_value.start.assert_called_once()

    def test_headphone_icon(self):
        # Simulate both Windows taskbar themes without changing the OS settings.
        for light in (0, 1):
            window = Mock(closing=False, tray_state=None)
            with patch("receiver_ui.QSettings") as settings:
                settings.return_value.value.return_value = light
                for status in ("available", "playing", "available"):
                    window.panel.property.return_value = status
                    ReceiverWindow.refresh_tray(window)
                    icon = window.tray.setIcon.call_args.args[0]
                    self.assertEqual({s.width() for s in icon.availableSizes()}, {16, 20, 24, 32, 40, 48, 64})
                    for side in (16, 20, 24, 32, 40, 48, 64):
                        image = icon.pixmap(QSize(side, side), 1.0).toImage()
                        dot = image.pixelColor(side//2, int(side*.76))
                        cup = image.pixelColor(int(side*.84), int(side*.78))
                        self.assertGreater(dot.alpha(), 175)
                        self.assertGreater(cup.alpha(), 175)
                        self.assertEqual(cup.saturation(), 0)
                        self.assertAlmostEqual(cup.red(), 0 if light else 255, delta=4)
                        self.assertEqual(dot.green() > dot.red(), status == "playing")
                        self.assertLess(image.pixelColor(0, 0).alpha(), 5)

    def test_tray_and_rename(self):
        class Demo(ReceiverWindow):
            def start_receiver(self):
                pass

        for code in ("es", "en"):
            labels = load_translations(code)
            with (self.subTest(code=code), TemporaryDirectory() as temp,
                  patch.dict(os.environ, LOCALAPPDATA=temp), patch.dict(TEXT, labels),
                  patch("receiver_ui.QSystemTrayIcon") as tray,
                  patch("receiver_ui.QInputDialog") as edit):
                w = Demo()
                try:
                    w.start_in_tray()
                    self.assertEqual(w.windowTitle(), "AirLink \u00b7 v4.3.0")
                    self.assertEqual(labels["quit"], "Salir de AirLink" if code == "es" else "Quit AirLink")
                    self.assertEqual([a.text() for a in w.menu.actions() if not a.isSeparator()],
                                     [labels[k] for k in ("toggle", "detailsTitle", "quit")])
                    w.read_status(b"serving on 127.0.0.1")
                    tray.return_value.setToolTip.assert_called_with("AirLink · " + labels["available"])
                    edit.return_value.exec.return_value = 0
                    w.edit_name()
                    edit.return_value.setOkButtonText.assert_called_with(labels["save"])
                    edit.return_value.setCancelButtonText.assert_called_with(labels["cancel"])
                finally:
                    w.tray = None
                    w.close()
                    for handler in w.diagnostics.handlers[:]:
                        w.diagnostics.removeHandler(handler)
                        handler.close()
                    w.deleteLater()
                    QTest.qWait(20)

    def test_wave(self):
        from PySide6.QtQml import QJSEngine
        engine = QJSEngine()
        result = engine.evaluate((Path(__file__).parent/"ui"/"Wave.js").read_text(encoding="utf8"))
        self.assertFalse(result.isError())
        height = engine.globalObject().property("heightAt")
        values = lambda t: [height.call([i/96, t]).toNumber() for i in range(97)]
        for second in range(16):
            line = values(second)
            self.assertTrue(all(0 < h < 164 for h in line))
            # Compare at the same travelling positions, compensating for the translation.
            moved = values(second + 8.5/16)
            self.assertGreater(max(abs(a-b) for a,b in zip(line, moved[6:])), 5)

    def test_palette(self):
        pic = QImage(64, 64, QImage.Format.Format_RGB32)
        for color in ('#d51610', '#29c263', '#365acc', '#b416ae', '#ef9d22'):
            pic.fill(QColor(color))
            for x in range(18):
                for y in range(64):
                    pic.setPixelColor(x, y, QColor('#1122ca'))
            upper, lower = palette(pic)
            a = QColor(upper).hue()
            b = QColor(color).hue()
            self.assertLess(min(abs(a-b),360-abs(a-b)), 15)
            self.assertLess(QColor(lower).valueF(), .30)
        pic.fill(QColor('#dddddd'))
        self.assertLess(QColor(palette(pic)[0]).saturationF(), .05)

    def test_window(self):
        for lang in ("es", "en"):
            with self.subTest(language=lang), patch.dict(TEXT, load_translations(lang)):
                self.check_window()

    def check_window(self):
        # Avoid starting a second receiver and touching the user's settings.
        class Demo(ReceiverWindow):
            def start_receiver(self):
                self.read_status(b'serving on 127.0.0.1')

        with TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp):
            w = Demo()
            try:
                w.show()
                QTest.qWait(250)
                self.assertTrue(w.panel.property("idle"))
                self.assertEqual(w.panel.property("statusText"), TEXT["available"])
                wave = w.panel.findChild(QObject, "idleWave")
                before = wave.property("seconds")
                QTest.qWait(160)
                self.assertGreater(wave.property("seconds"), before)
                self.assertEqual(w.player.memory.buf[15], 1)
                self.assertEqual(w.panel.property("sky").name(), "#4a4a4d")
                w.read_status(b'PCM_OUTPUT_ACTIVE\tAudio\tALAC\t48000\t2\t24\t48000\t24\t2')
                self.assertTrue(w.panel.property("playing"))
                self.assertEqual(w.panel.property("statusText"), TEXT["playing"])
                self.assertIn('24 bits', w.panel.property('inputText'))
                paused = wave.property("seconds")
                QTest.qWait(140)
                self.assertEqual(wave.property("seconds"), paused)
                image = QImage(256,256,QImage.Format.Format_RGB32)
                image.fill(QColor('#c43511'))
                file = str(w.audio_notice)+'.cover-test.jpg'
                self.assertTrue(image.save(file))
                event = dict(title='Canción muy larga de prueba ' * 3, artist='Artista', artwork=file)
                w.read_status(b'NOW_PLAYING\t'+json.dumps(event).encode())
                QTest.qWait(650)
                self.assertEqual(w.panel.property("artist"), 'Artista')
                self.assertTrue(w.player.current)
                self.assertGreater(w.player.grabFramebuffer().pixelColor(160,165).red(), 150)
                self.assertLess(w.panel.property("sky").hue(), 30)
                QTest.mouseClick(w.player, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(304,28))
                QTest.qWait(290)
                self.assertTrue(w.panel.property("details"))
                self.assertEqual(w.player.memory.buf[15],0)
                label = w.panel.findChild(QObject, "description")
                def hover(widget, point):
                    # Inject local Qt events so the real pointer cannot interrupt a hover.
                    event = QMouseEvent(QEvent.Type.MouseMove, QPointF(point),
                                        QPointF(widget.mapToGlobal(point)), Qt.NoButton,
                                        Qt.NoButton, Qt.NoModifier)
                    self.app.sendEvent(widget, event)
                rows = [TEXT[k] for k in ("nameHelp","statusHelp","inputHelp","outputHelp","speakerHelp")]
                for i in (0,1,2,3,4,3,2,1,0):
                    hover(w.player, QPoint(337 if i == 0 else 86, 88+62*i))
                    QTest.qWait(165)
                    self.assertTrue(label.property("text").startswith(rows[i]), (i,label.property("text")))
                for i in (1,4,2,3):
                    hover(w.player, QPoint(152, 88+62*i))
                    QTest.qWait(12)
                w.panel.setProperty("speaker", "Nuevo parlante")
                QTest.qWait(165)
                self.assertTrue(label.property("text").startswith(rows[3]))
                hover(w.player, QPoint(110, 430))
                QTest.qWait(160)
                self.assertEqual(label.property("text"), "")
                w.read_status(b'AIRPLAY_SESSION_ENDED')
                self.assertFalse(w.panel.property("songTitle"))
                self.assertFalse(w.player.current)
                self.assertEqual(w.panel.property("speaker"),"—")
            finally:
                w.close()
                for handler in w.diagnostics.handlers[:]:
                    w.diagnostics.removeHandler(handler)
                    handler.close()
                w.deleteLater()
                QTest.qWait(50)


if __name__ == '__main__':
    import unittest
    unittest.main()
