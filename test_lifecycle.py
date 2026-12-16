"""No active receiver or personal data are needed for these tests."""
import logging
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from app_lifecycle import Instance, clean_cache, TrayState

class Lifetime(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_second_launch(self):
        name = "Local\\Test-" + uuid.uuid4().hex
        events = []
        first = Instance(name)
        try:
            self.assertTrue(first.first)
            first.listen(lambda: events.append(True))
            second = Instance(name)
            self.assertFalse(second.first)
            second.close()
            import time
            deadline = time.monotonic() + 2
            while not events and time.monotonic() < deadline:
                time.sleep(.01)
                self.app.processEvents()
            self.assertEqual(events, [True])
        finally:
            first.close()
        third = Instance(name)
        self.assertTrue(third.first)
        third.close()

    def test_hidden(self):
        with TemporaryDirectory() as folder:
            state = TrayState(Path(folder)/uuid.uuid4().hex, "PC")
            try:
                self.assertEqual(state.memory.buf[15], 0)
                state.metadata('{"title":"T", "artist":"A"}')
                self.assertEqual(state.property("songTitle"),"T")
                state.reset()
                self.assertEqual(state.property("artist"),"")
            finally:
                state.clean()

    def test_cached_versions(self):
        with TemporaryDirectory() as folder:
            data = Path(folder).resolve()
            def runtime(num):
                d = data/"runtime"/f"{num:020x}"
                d.mkdir(parents=True)
                for name in ("ap2", "DLLs", "Lib"):
                    (d/name).mkdir()
                for name in ("python.exe","pythonw.exe","python313.dll","ap2-receiver.py","receiver_ui.py","fp_decrypt.py"):
                    (d/name).touch()
                QTest.qWait(20)
                return d
            obsolete, foreign, running, last, current = [runtime(i) for i in range(5)]
            (foreign/"my-song.flac").touch()
            personal = data/"pairings"
            personal.mkdir()
            with patch("psutil.process_iter") as processes:
                processes.return_value = [type("Proc", (), dict(info=dict(exe=str(running/"python.exe"))))()]
                clean_cache(data, current, logging.getLogger("test"))
            self.assertFalse(obsolete.exists())
            self.assertTrue(all(d.exists() for d in [last, foreign, running, current, personal]))
