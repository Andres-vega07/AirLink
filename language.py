"""Select a UI catalog once per process, before showing the tray or panel."""
import ctypes
import json
import locale
from pathlib import Path
import re

CATALOGS = Path(__file__).with_name("translations")


def display_language():
    """Use the Windows display language, independently of regional formats."""
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        name = locale.windows_locale.get(lang_id)
        if name:
            return name
    except (AttributeError, OSError):
        pass
    from PySide6.QtCore import QLocale
    languages = QLocale.system().uiLanguages()
    return languages[0] if languages else "en"


def read_catalog(code, folder):
    data = json.loads((folder / f"{code}.json").read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("code") != code:
        raise ValueError(f"Invalid catalog: {code}")
    strings = data.get("translations")
    if not isinstance(strings, dict):
        raise ValueError(f"Missing translations: {code}")
    return {key: value for key, value in strings.items() if isinstance(value, str) and value.strip()}


def load_translations(language=None, folder=CATALOGS):
    code = re.split("[-_]", language or display_language())[0].lower()
    strings = read_catalog("en", folder)
    if code != "en" and re.fullmatch("[a-z]{2,3}", code):
        try:
            strings.update(read_catalog(code, folder))
        except (OSError, ValueError):
            pass  # Missing or malformed optional catalog: keep the English defaults.
    return strings


TEXT = load_translations()
