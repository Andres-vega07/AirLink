import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from language import CATALOGS, load_translations, read_catalog
from receiver_ui import ReceiverWindow


class LanguageTests(TestCase):
    def test_windows_display_language(self):
        for lang_id, expected in [(0x080A, "es"), (0x240A, "es"), (0x0409, "en"), (0x040C, "en")]:
            with patch("language.ctypes.windll.kernel32.GetUserDefaultUILanguage", return_value=lang_id):
                self.assertEqual(load_translations(), read_catalog(expected, CATALOGS))

    def test_complete_catalogs(self):
        en = read_catalog("en", CATALOGS)
        es = read_catalog("es", CATALOGS)
        self.assertEqual(es.keys(), en.keys())
        for strings in (es, en):
            self.assertEqual(strings["chooseReceiver"].count("{name}"), 1)
        for region in ("ES-co", "es_ES", "es-419"):
            self.assertEqual(load_translations(region), es)
        self.assertEqual(load_translations("ja-JP"), en)

    def test_partial_or_invalid_catalog(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder/"en.json").write_bytes((CATALOGS/"en.json").read_bytes())
            pt = folder/"pt.json"
            pt.write_text(json.dumps({"code": "pt", "translations": {"playing": "Tocando", "idle": ""}}))
            strings = load_translations("pt-BR", folder)
            self.assertEqual(strings["playing"], "Tocando")
            self.assertEqual(strings["available"], "Available on AirPlay")
            pt.write_text("{")
            self.assertEqual(load_translations("pt-PT", folder), load_translations("en"))

    def test_audio_format(self):
        for code, expected in [("es", "44,1 kHz · 16 bits · Estéreo"), ("en", "44.1 kHz · 16 bits · Stereo")]:
            with patch("receiver_ui.TEXT", load_translations(code)):
                self.assertEqual(ReceiverWindow.audio_details("ALAC", 44100, "16", "2"), "ALAC · " + expected)
