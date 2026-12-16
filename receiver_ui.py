import os
import socket
import sys
import subprocess
import threading
import uuid
import time
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import netifaces
from PySide6.QtCore import Signal, Qt, QTimer, QSettings, QPoint, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QGuiApplication, QCursor
from PySide6.QtWidgets import (
    QApplication, QInputDialog, QMessageBox, QVBoxLayout, QWidget, QMenu, QSystemTrayIcon,
)

from app_lifecycle import Instance, TrayState, clean_cache


OVERFLOW_CLASSES = ("TopLevelWindowForOverflowXamlIsland", "NotifyIconOverflowWindow")


def tray_popup():
    """Remember the overflow itself, even if the cursor is over a XAML child."""
    if sys.platform != "win32":
        return None
    import ctypes as ct
    from ctypes import wintypes as win
    user = ct.WinDLL("user32", use_last_error=True)
    user.FindWindowW.argtypes = [win.LPCWSTR, win.LPCWSTR]
    user.FindWindowW.restype = win.HWND
    user.IsWindowVisible.argtypes = [win.HWND]
    for name in OVERFLOW_CLASSES:
        handle = user.FindWindowW(name, None)
        if handle and user.IsWindowVisible(handle):
            return handle
    return None


def is_overflow_button(button):
    name = (button.CurrentName or "").casefold()
    return (button.CurrentAutomationId == "SystemTrayIcon" and
            any(word in name for word in ("iconos ocultos", "íconos ocultos", "hidden icons",
                                          "iconos escondidos", "ocultar iconos", "ocultar íconos")))


def collapse_overflow(popup, log):
    """Use the same accessible arrow as a click on the tray chevron."""
    import ctypes as ct
    from ctypes import wintypes as win
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()
    try:
        shell = ct.WinDLL("user32")
        shell.FindWindowW.argtypes = [win.LPCWSTR, win.LPCWSTR]
        shell.FindWindowW.restype = win.HWND
        u = comtypes.client.GetModule("UIAutomationCore.dll")
        api = comtypes.client.CreateObject(u.CUIAutomation, interface=u.IUIAutomation)
        taskbar = api.ElementFromHandle(shell.FindWindowW("Shell_TrayWnd", None))
        only_icons = api.CreatePropertyCondition(u.UIA_AutomationIdPropertyId, "SystemTrayIcon")
        icons = taskbar.FindAll(u.TreeScope_Descendants, only_icons)
        for i in range(icons.Length):
            button = icons.GetElement(i)
            if not is_overflow_button(button):
                continue
            for pattern_id, interface, method in (
                (u.UIA_ExpandCollapsePatternId, u.IUIAutomationExpandCollapsePattern, "Collapse"),
                (u.UIA_InvokePatternId, u.IUIAutomationInvokePattern, "Invoke"),
                (u.UIA_TogglePatternId, u.IUIAutomationTogglePattern, "Toggle"),
                (u.UIA_LegacyIAccessiblePatternId, u.IUIAutomationLegacyIAccessiblePattern, "DoDefaultAction")
            ):
                try:
                    pattern = button.GetCurrentPattern(pattern_id)
                    if not pattern:
                        continue
                    control = pattern.QueryInterface(interface)
                    if tray_popup() != popup:
                        return
                    getattr(control, method)()
                    log.info("TRAY arrow %s", method)
                    return
                except (comtypes.COMError, ValueError):
                    continue
            log.info("TRAY no supported pattern")
            return
        log.info("TRAY arrow not found among %s icons", icons.Length)
    except Exception as exc:
        log.warning("TRAY %s", type(exc).__name__)
    finally:
        comtypes.CoUninitialize()


def dismiss_tray_popup(window, popup):
    if not popup or window.closing or tray_popup() != popup:
        return
    # UI Automation must not block the Qt animation or audio.
    worker = threading.Thread(target=collapse_overflow, args=(popup, window.diagnostics), daemon=True)
    worker.start()
    QTimer.singleShot(850, lambda: window.diagnostics.info("TRAY overflow_visible=%s", tray_popup() == popup))


class ReceiverWindow(QWidget):
    output_line = Signal(bytes)
    process_ended = Signal(int)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("OpenAirPlay · v4.2")
        self.tray = None
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(376, 486)
        self.process = None
        self.audio_notice = Path(os.environ["LOCALAPPDATA"], "OpenAirPlay", f"playback-{uuid.uuid4().hex}.state")
        self.audio_notice.parent.mkdir(parents=True, exist_ok=True)
        self.diagnostics = logging.getLogger("receiver.session")
        self.diagnostics.setLevel(logging.INFO)
        self.diagnostics.propagate = False
        try:
            handler = RotatingFileHandler(self.audio_notice.parent / "session.log", maxBytes=128000, backupCount=1, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
            self.diagnostics.addHandler(handler)
        except OSError:
            self.diagnostics.addHandler(logging.NullHandler())
        self.notice_timer = QTimer(self)
        self.notice_timer.timeout.connect(self.check_audio_notice)
        self.session_active = False
        self.route_missing = False
        self.failures = 0
        self.started_at = 0.0
        self.output_line.connect(self.read_status)
        self.process_ended.connect(self.finished)
        self.closing = False
        self.listening = False
        self.stopping = False
        self.problem = ""

        self.default_name = socket.gethostname()
        self.settings = QSettings(str(self.audio_notice.parent / "window.ini"), QSettings.Format.IniFormat)
        self.name = self.settings.value("receiverName", "") or self.default_name
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.timeout.connect(self.start_receiver)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.player = self.panel = TrayState(self.audio_notice, self.name)
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("ui") / "OpenAirPlay.ico")))
        self.notice_timer.timeout.connect(self.refresh_tray)
        self.process_ended.connect(self.refresh_tray)
        self.output_line.connect(self.update_tray_status)
        self.network = None
        self.last_check = time.monotonic()
        self.health = QTimer(self)
        self.health.timeout.connect(self.check_health)
        self.health.start(2500)
        self.endpoint = None
        QTimer.singleShot(0, self.start_receiver)

    def load_panel(self):
        if isinstance(self.player, TrayState):
            self.player = self.player.mount(self)
            self.panel = self.player.panel
            self.player.show()

    def showEvent(self, event):
        self.load_panel()
        super().showEvent(event)
        self.player.set_meter(True)

    def hideEvent(self, event):
        if not isinstance(self.player, TrayState):
            self.player.set_meter(False)
        super().hideEvent(event)

    @staticmethod
    def network_state():
        try:
            route = netifaces.gateways().get("default", {}).get(netifaces.AF_INET)
            if route:
                ip = netifaces.ifaddresses(route[1])[netifaces.AF_INET][0]["addr"]
                if ip and ip != "0.0.0.0":
                    return (route[0], route[1], ip)
        except (KeyError, IndexError, ValueError, OSError):
            pass
        return None

    @staticmethod
    def default_endpoint():
        try:
            from pycaw.pycaw import AudioUtilities
            return AudioUtilities.GetSpeakers().id
        except Exception:
            return None  # No default endpoint during a device change.

    def check_output(self):
        if not self.session_active or self.stopping or self.closing:
            return
        current = self.default_endpoint()
        if current is None:
            if self.endpoint is not None:
                self.panel.setProperty("speaker", "—")
                self.panel.setProperty("hint", "Esperando una salida de sonido en Windows.")
            self.endpoint = None
            return
        if current != self.endpoint:
            try:
                Path(str(self.audio_notice) + ".switch").touch()
                self.endpoint = current
                self.notice_timer.start(300)
                self.diagnostics.info("Windows output changed")
            except OSError:
                # A transient file lock should not disconnect the iPhone.
                self.diagnostics.warning("Will retry audio output switch")

    def check_health(self):
        now = time.monotonic()
        resumed = now - self.last_check > 12
        self.last_check = now
        if self.closing or self.stopping or not self.process:
            return
        route = self.network_state()
        # Windows can briefly lose its default route while changing access points.
        if not resumed and not route and not self.route_missing:
            self.route_missing = True
            return
        self.route_missing = False
        if resumed or route != self.network:
            self.diagnostics.info("Resume or network change")
            self.restart()
            return
        if self.listening and now - self.started_at >= 30:
            self.failures = 0
        self.check_output()

    def edit_name(self):
        value, ok = QInputDialog.getText(
            self, "Nombre en AirPlay",
            "Nombre que verá el iPhone. Deja el campo vacío para usar el nombre del PC."
            "\nGuardar un cambio reinicia la conexión.", text=self.name)
        if not ok:
            return
        name = value.strip() or self.default_name
        if len(name.encode("utf-8")) > 63 or "." in name or not name.isprintable():
            QMessageBox.warning(self, "Nombre en AirPlay", "Usa un nombre más corto, sin puntos ni saltos de línea.")
            return
        if name == self.name:
            return
        self.name = name
        self.panel.setProperty("receiverName", name)
        self.settings.setValue("receiverName", "" if name == self.default_name else name)
        self.restart()

    def restart(self):
        if self.closing:
            return
        self.settings.sync()
        self.retry.stop()
        self.problem = ""
        self.panel.setProperty("hint", "Reiniciando el receptor. Vuelve a seleccionarlo en el iPhone.")
        if self.process:
            self.stop()
        else:
            self.start_receiver()

    def start_receiver(self):
        if self.process is not None or self.closing:
            return
        self.retry.stop()
        self.listening = False
        self.stopping = False
        self.route_missing = False
        if self.settings.value("sessionPIN", False, type=bool):
            self.panel.setProperty("statusText", "Receptor detenido")
            self.panel.setProperty("hint", "Hay un PIN activo de una versi\u00f3n anterior. Tiempo real no admite PIN. Para conservar esa protecci\u00f3n, utiliza la v3.4.")
            return
        route = self.network = self.network_state()
        if not route:
            self.panel.setProperty("statusText", "Falta una conexión de red")
            self.panel.setProperty("hint", "El receptor se activará al recuperar la conexión.")
            self.retry.start(4000)
            return

        self.problem = ""
        self.started_at = self.last_check = time.monotonic()
        self.panel.setProperty("inputText", "—")
        self.panel.setProperty("outputText", "—")
        self.panel.setProperty("statusText", "Iniciando…")
        self.diagnostics.info("MODE lossless v4.2")
        self.panel.setProperty("hint", "Conectando con la red local.")
        args = ["--managed", "-m=" + self.name, "-n", route[1]]
        engine = sys.executable
        if not getattr(sys, "frozen", False):
            engine = str(Path(sys.executable).with_name("python.exe"))
            args[:0] = ["-u", str(Path(__file__).with_name("ap2-receiver.py"))]
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env.pop("OPENAIRPLAY_SESSION_PIN", None)
        env["OPENAIRPLAY_PLAYBACK_NOTICE"] = str(self.audio_notice)
        try:
            self.audio_notice.unlink(missing_ok=True)
            Path(str(self.audio_notice) + ".switch").unlink(missing_ok=True)
            self.process = subprocess.Popen(
                [engine, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as error:
            self.problem = str(error)
            self.finished(1)
            return
        threading.Thread(target=self.watch_engine, args=(self.process,), daemon=True).start()

    def check_audio_notice(self):
        if not self.session_active or self.stopping or self.closing or not self.process:
            return
        try:
            marker = self.audio_notice.read_bytes()
            self.audio_notice.unlink(missing_ok=True)
        except OSError:
            return
        self.read_status(marker)

    def clear_session(self):
        self.session_active = False
        self.notice_timer.stop()
        self.endpoint = None
        self.player.reset()
        for key in ("speaker", "inputText", "outputText"):
            self.panel.setProperty(key, "—")
        for notice in (self.audio_notice, Path(str(self.audio_notice) + ".switch")):
            try:
                notice.unlink(missing_ok=True)
            except OSError:
                self.diagnostics.warning("Playback notice busy during disconnect")

    def watch_engine(self, process):
        with process.stdout:
            for line in process.stdout:
                if not line.startswith(b"NOW_PLAYING\t") and b"Negotiated audio format:" in line:
                    # The fresh worker has not started playback yet. Discard any
                    # late notice from the last worker before queuing this event.
                    try:
                        self.audio_notice.unlink(missing_ok=True)
                    except OSError:
                        self.diagnostics.warning("Playback notice busy during setup")
                self.output_line.emit(line)
        self.process_ended.emit(process.wait())

    @staticmethod
    def audio_details(codec, hz, bits, channels):
        rate = f"{int(hz) / 1000:g}".replace(".", ",")
        layout = "Estéreo" if channels == "2" else "Mono"
        depth = f"{bits} bits" if bits != "0" else "bits N/A"
        return f"{codec} · {rate} kHz · {depth} · {layout}"

    def read_status(self, raw):
        line = raw.decode(errors="replace")
        if self.stopping or self.closing:
            return
        if line.startswith("NOW_PLAYING\t"):
            self.player.metadata(line.split("\t", 1)[1])
            self.diagnostics.info("TRACK title=%s artist=%s cover=%s",
                                  bool(self.panel.property("songTitle")),
                                  bool(self.panel.property("artist")), bool(self.player.current))
            return
        if line.startswith("SESSION "):
            self.diagnostics.info("%s", line.strip()[:90])
        elif "Error:" in line or "Exception:" in line:
            self.diagnostics.info("ERROR %s", line.split(":", 1)[0][:60])
        elif "Negotiated audio format:" in line:
            self.diagnostics.info("FORMAT %s", line.split("Negotiated audio format:")[-1].strip()[:90])
        elif "AIRPLAY_SESSION_ENDED" in line:
            self.diagnostics.info("END")
        if line.startswith("SESSION AUDIO_FAILED"):
            self.problem = "Se interrumpió el audio. Vuelve a seleccionar el PC cuando esté disponible."
            self.stop()
            return
        if "serving on " in line and not self.problem:
            self.listening = True
            self.panel.setProperty("statusText", "Disponible en AirPlay")
            self.panel.setProperty("hint", f"Elige «{self.name}» en la salida de audio del iPhone.")
        if "Negotiated audio format:" in line:
            self.session_active = True
            self.endpoint = self.default_endpoint()
            self.notice_timer.start(300)
            self.panel.setProperty("speaker", "—")
            self.panel.setProperty("statusText", "Conectado")
            self.panel.setProperty("inputText", "Esperando audio…")
            self.panel.setProperty("outputText", "—")
            self.panel.setProperty("hint", "Esperando las primeras muestras de audio.")
        if line.startswith("PCM_OUTPUT_ACTIVE\t"):
            fields = line.strip().split("\t")
            if len(fields) != 9:
                return
            _, speaker, codec, hz, channels, bits, out_hz, out_bits, out_channels = fields
            self.panel.setProperty("inputText", self.audio_details(codec, hz, bits, channels))
            self.panel.setProperty("outputText", self.audio_details("PCM", out_hz, out_bits, out_channels))
            self.panel.setProperty("speaker", speaker)
            self.panel.setProperty("statusText", "Reproduciendo")
            self.panel.setProperty("hint", "")
            if self.session_active:
                # Reopening an audio device generates a new marker; no need to poll rapidly.
                self.notice_timer.start(2000)
            self.diagnostics.info("INPUT %s %s %s %s OUTPUT PCM %s %s %s", codec, hz, bits, channels, out_hz, out_bits, out_channels)
            if bits == "24" and out_bits == "16":
                self.panel.setProperty("hint", "La entrada es de 24 bits. Windows acept\u00f3 la salida PCM a 16 bits.")
        if "OSError:" in line and ("output" in line.lower() or "999" in line):
            self.panel.setProperty("hint", "Windows rechazó la salida de audio. Revisa la salida predeterminada de Windows.")
        if "AIRPLAY_SESSION_ENDED" in line:
            self.clear_session()
            self.panel.setProperty("statusText", "Disponible en AirPlay")
            self.panel.setProperty("hint", f"Elige «{self.name}» en la salida de audio del iPhone.")
        if not self.listening and ("[WinError 10048]" in line or "[WinError 10013]" in line or "mDNS exception during registration:" in line):
            self.problem = "Cierra la otra instancia de OpenAirPlay y vuelve a intentarlo."
            self.panel.setProperty("statusText", "Receptor ocupado")
            self.panel.setProperty("hint", self.problem)
            if self.tray and not self.failures:
                self.tray.showMessage("OpenAirPlay", self.problem)
            self.stop()

    def stop(self):
        if self.stopping or self.process is None:
            return
        self.stopping = True
        self.notice_timer.stop()
        self.panel.setProperty("statusText", "Deteniendo…")
        try:
            self.process.stdin.write(b"stop\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            pass

    def finished(self, code):
        self.listening = False
        self.clear_session()
        if self.process is not None:
            try:
                self.process.stdin.close()
            except (OSError, ValueError):
                pass  # The receiver may already have closed its pipe.
            self.process = None
        if self.closing:
            QTimer.singleShot(0, self.close)
        elif self.stopping and not self.problem:
            self.retry.start(250)
        else:
            self.panel.setProperty("statusText", "Reconectando…")
            self.panel.setProperty("hint", self.problem or "Reintentando la conexión con la red local.")
            # Repeated port conflicts or an unavailable audio device must not cause a spin.
            delay = min(30000, 1000 * 2**self.failures)
            self.failures = min(5, self.failures + 1)
            self.diagnostics.info("Retry after exit %s in %d ms", code, delay)
            self.retry.start(delay)

    def start_in_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.show()
            return
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.tray = QSystemTrayIcon(self)
        self.tray_state = None
        self.refresh_tray()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.refresh_tray)
        self.menu = QMenu(self)
        self.menu.addAction("Mostrar u ocultar", self.toggle_panel)
        self.menu.addAction("Detalles de audio", self.show_details)
        self.menu.addSeparator()
        self.menu.addAction("Salir de OpenAirPlay", self.quit_receiver)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_clicked)
        self.slide = QPropertyAnimation(self, b"pos", self)
        self.slide.setDuration(300)
        self.slide.finished.connect(self.slide_finished)
        self.opening = False
        self.tray.show()

    def update_tray_status(self, line):
        if b"SESSION" in line or b"serving on " in line or b"Negotiated audio" in line:
            self.refresh_tray()

    def refresh_tray(self, *_):
        if not self.tray or self.closing:
            return
        # Windows can use different themes for the taskbar and for apps.
        theme = QSettings(r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                          QSettings.Format.NativeFormat)
        light = int(theme.value("SystemUsesLightTheme", 0)) == 1
        status = self.panel.property("statusText")
        if (light, status) == self.tray_state:
            return
        self.tray_state = light, status
        name = "logo-black.png" if light else "logo-white.png"
        glyph = QPixmap(str(Path(__file__).with_name("ui") / name))
        if status == "Reproduciendo" and not glyph.isNull():
            # Sólo el punto Wi-Fi queda en este recuadro del recurso de 512 px.
            # SourceAtop conserva la transparencia y el contorno en cada tamaño.
            with QPainter(glyph) as painter:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
                painter.fillRect(212, 344, 88, 88, QColor("#008557" if light else "#74edbd"))
        icon = QIcon()
        for side in (16, 20, 24, 32, 40, 48, 64):
            pix = glyph.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            icon.addPixmap(pix)
        self.tray.setIcon(icon)
        self.tray.setToolTip("OpenAirPlay · " + status)

    def reveal(self):
        if self.closing:
            return
        self.diagnostics.info("Existing instance activated")
        if not self.tray:
            self.showNormal()
        elif not self.opening:
            self.toggle_panel()
        self.raise_()
        self.activateWindow()

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            popup = tray_popup()
            self.toggle_panel()
            # Explorer can reclaim focus until it finishes the tray click.
            QTimer.singleShot(55, lambda: dismiss_tray_popup(self, popup))

    def show_details(self):
        self.load_panel()
        self.panel.setProperty("details", True)
        if not self.opening:
            self.toggle_panel()

    def toggle_panel(self):
        if self.closing:
            return
        self.slide.stop()
        self.opening = not self.opening
        if not self.isVisible():
            self.load_panel()
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            self.setScreen(screen)
            self.ensurePolished()
            self.layout().activate()
            self.winId()
            area = screen.availableGeometry()
            frame = self.frameGeometry()
            x = max(area.left(), area.right() + 1 - frame.width() - 8)
            y = max(area.top(), area.bottom() + 1 - frame.height() - 8)
            self.rest = QPoint(x, y)
            self.move(x, area.bottom() + 1)
            self.show()
        if self.opening:
            self.raise_()
            self.activateWindow()
            target = self.rest
        else:
            target = QPoint(self.x(), self.screen().availableGeometry().bottom() + 1)
        self.slide.setStartValue(self.pos())
        self.slide.setEndValue(target)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic if self.opening else QEasingCurve.Type.InCubic)
        self.slide.start()

    def slide_finished(self):
        if not self.opening:
            self.hide()
            self.panel.setProperty("details", False)

    def quit_receiver(self):
        self.closing = True
        if self.tray:
            self.slide.stop()
        self.retry.stop()
        self.close()

    def closeEvent(self, event):
        if self.tray and not self.closing:
            event.ignore()
            if self.opening:
                self.toggle_panel()
            return
        if self.process is not None:
            self.closing = True
            self.stop()
            event.ignore()
        else:
            self.player.clean()
            event.accept()
            if self.tray:
                self.tray.hide()
                QApplication.instance().quit()


def main():
    instance = Instance()
    try:
        if not instance.first:
            return 0
        app = QApplication(sys.argv[:1])
        window = ReceiverWindow()
        window.start_in_tray()
        instance.listen(window.reveal)
        app.setQuitOnLastWindowClosed(window.tray is None)

        def maintain():
            if window.listening and not window.closing:
                threading.Thread(target=clean_cache, args=(window.audio_notice.parent,
                                 Path(__file__).resolve().parent, window.diagnostics), daemon=True).start()
        QTimer.singleShot(15000, maintain)
        return app.exec()
    finally:
        instance.close()


if __name__ == "__main__":
    sys.exit(main())
