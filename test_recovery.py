"""Receiver lifecycle checks without opening the tray, devices or network ports."""
from io import BytesIO
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from receiver_ui import ReceiverWindow


class Session:
    set_status = ReceiverWindow.set_status
    check_health = ReceiverWindow.check_health
    check_output = ReceiverWindow.check_output
    start_receiver = ReceiverWindow.start_receiver
    restart = ReceiverWindow.restart
    stop = ReceiverWindow.stop
    finished = ReceiverWindow.finished
    clear_session = ReceiverWindow.clear_session
    check_audio_notice = ReceiverWindow.check_audio_notice
    read_status = ReceiverWindow.read_status
    audio_details = staticmethod(ReceiverWindow.audio_details)

    def __init__(self, folder):
        self.audio_notice = Path(folder) / "test.state"
        self.session_active = self.closing = self.stopping = self.route_missing = False
        self.listening = True
        self.endpoint = None
        self.network = ("router", "adapter", "address")
        self.network_state = Mock(return_value=self.network)
        self.default_endpoint = Mock(return_value="speakers")
        self.name = "Test"
        self.problem = ""
        self.started_at = self.last_check = time.monotonic()
        self.failures = 0
        self.panel = Mock()
        self.display = {}
        self.panel.setProperty.side_effect = self.display.__setitem__
        self.settings = Mock()
        self.settings.value.return_value = False
        self.process = Mock()
        self.player = Mock()
        self.tray = Mock()
        self.refresh_tray = Mock()
        self.retry = Mock()
        self.diagnostics = Mock()
        self.notice_timer = Mock()
        self.close = Mock()
        self.watch_engine = Mock()


class RecoveryTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.w = Session(folder.name)

    def test_transient_wifi_drop_then_offline(self):
        w = self.w
        w.network_state.side_effect = [None, w.network, None, None, None]
        for _ in range(3):
            w.check_health()
        self.assertFalse(w.stopping)
        w.default_endpoint.assert_not_called()
        w.check_health()
        w.process.stdin.write.assert_called_once_with(b"stop\n")
        w.finished(0)
        w.retry.start.assert_called_once_with(250)
        with patch("receiver_ui.subprocess.Popen") as popen:
            w.start_receiver()
            popen.assert_not_called()
            w.retry.start.assert_called_with(4000)

    def test_resume_then_route_change(self):
        w = self.w
        w.last_check -= 30
        w.check_health()
        w.check_health()
        w.process.stdin.write.assert_called_once_with(b"stop\n")
        w.finished(0)
        w.network_state.return_value = ("new", "adapter", "changed")
        with patch("receiver_ui.subprocess.Popen") as popen, patch("receiver_ui.threading.Thread"):
            w.start_receiver()
            w.start_receiver()
            popen.assert_called_once()
            self.assertEqual(w.network, w.network_state.return_value)
            self.assertFalse(w.stopping)
            w.network_state.return_value = ("other", "other", "another")
            w.check_health()
            self.assertTrue(w.stopping)

    def test_output_recovery_and_late_markers(self):
        w = self.w
        w.read_status(b"Negotiated audio format: ALAC")
        w.notice_timer.start.assert_called_with(300)
        marker = b"PCM_OUTPUT_ACTIVE\tDevice\tALAC\t44100\t2\t16\t44100\t16\t2"
        w.audio_notice.write_bytes(marker)
        w.check_audio_notice()
        w.notice_timer.start.assert_called_with(2000)
        w.default_endpoint.return_value = None
        w.check_health()
        self.assertEqual(w.display["speaker"], "—")
        w.default_endpoint.return_value = "USB"
        with patch.object(Path, "touch", side_effect=PermissionError):
            w.check_health()
            self.assertFalse(w.stopping)
        w.check_health()
        change = Path(str(w.audio_notice) + ".switch")
        self.assertTrue(change.exists())
        self.assertEqual(w.endpoint, "USB")
        w.audio_notice.write_bytes(marker)
        w.read_status(b"AIRPLAY_SESSION_ENDED")
        self.assertFalse(change.exists() or w.audio_notice.exists())
        w.audio_notice.write_bytes(marker)
        w.check_audio_notice()
        self.assertEqual(w.display["statusKey"], "available")
        w.notice_timer.stop.assert_called()
        w.output_line = Mock()
        w.process_ended = Mock()
        w.process.stdout = BytesIO(b"Negotiated audio format: ALAC\n")
        ReceiverWindow.watch_engine(w, w.process)
        self.assertFalse(w.audio_notice.exists())
        w.output_line.emit.assert_called_once()

    def test_failure_backoff_and_stable_reset(self):
        w = self.w
        with patch("receiver_ui.subprocess.Popen", side_effect=OSError("Unavailable")):
            w.read_status(b"SESSION AUDIO_FAILED")
            w.finished(1)
            w.retry.start.assert_called_with(1000)
            for delay in (2000, 4000, 8000, 16000, 30000, 30000):
                w.start_receiver()
                w.retry.start.assert_called_with(delay)
        w.process = Mock()
        w.listening = True
        w.started_at -= 40
        w.check_health()
        self.assertEqual(w.failures, 0)

    def test_close_with_broken_pipe(self):
        w = self.w
        w.closing = True
        w.process.stdin.write.side_effect = BrokenPipeError
        w.process.stdin.close.side_effect = BrokenPipeError
        with patch("receiver_ui.QTimer.singleShot") as later:
            w.stop()
            w.finished(1)
            later.assert_called_once_with(0, w.close)
        w.retry.start.assert_not_called()
