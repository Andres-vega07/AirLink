"""Lifetime of the Windows tray application and its disposable runtime cache."""
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import time
from ctypes import wintypes
import threading
from PySide6.QtCore import QObject, Signal, Qt

from language import TEXT
from ap2.connections.spectrum import open_meter

EVENT = r"Local\OpenAirPlay.Player.4"


class Instance(QObject):
    """An auto-reset event wakes the first window without polling or a TCP port."""
    requested = Signal()

    def __init__(self, name=EVENT):
        super().__init__()
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.CreateEventW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = kernel.SetEvent.argtypes = (wintypes.HANDLE,)
        self.kernel = kernel
        ctypes.set_last_error(0)
        self.handle = kernel.CreateEventW(None, False, False, name)
        error = ctypes.get_last_error()
        if not self.handle:
            raise ctypes.WinError(error)
        self.first = error != 183  # ERROR_ALREADY_EXISTS
        self.worker = None
        self.stopping = False
        if not self.first:
            kernel.SetEvent(self.handle)

    def listen(self, callback):
        self.requested.connect(callback, Qt.ConnectionType.QueuedConnection)
        self.kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        self.worker = threading.Thread(target=self.wait, daemon=True)
        self.worker.start()

    def wait(self):
        while self.kernel.WaitForSingleObject(self.handle, 0xffffffff) == 0:
            if self.stopping:
                return
            self.requested.emit()

    def close(self):
        if self.worker:
            self.stopping = True
            self.kernel.SetEvent(self.handle)
            self.worker.join()
            self.worker = None
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class TrayState:
    """Keep only the latest track and 16 bytes of IPC until the first opening."""
    def __init__(self, notice, name):
        self.notice = notice
        self.values = dict(receiverName=name, statusKey="starting", hint=TEXT["connecting"],
                           inputText="—", outputText="—", speaker="—", songTitle="", artist="")
        self.current = ""
        try:
            self.memory = open_meter(notice, create=True)
        except OSError:
            self.memory = None

    def setProperty(self, key, value):
        self.values[key] = value

    def property(self, key):
        return self.values.get(key)

    def reset(self):
        self.values.update(songTitle="", artist="")
        self.current = ""

    def metadata(self, raw):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return
        if isinstance(data, dict):
            for key, field in (("title", "songTitle"), ("artist", "artist")):
                if isinstance(data.get(key), str):
                    self.values[field] = " ".join(data[key].split())[:512]
            if isinstance(data.get("artwork"), str):
                self.current = data["artwork"]

    def mount(self, window):
        from player_ui import Player
        widget = Player(window, self.memory)
        for key, value in self.values.items():
            widget.panel.setProperty(key, value)
        if self.current:
            widget.set_cover(self.current)
        window.layout().addWidget(widget)
        self.memory = None
        return widget

    def clean(self):
        if self.memory is not None:
            self.memory.close()
            self.memory.unlink()
            self.memory = None
        for path in (self.notice, Path(str(self.notice)+".tmp"),
                     *self.notice.parent.glob(self.notice.name+".cover-*")):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def generated_runtime(folder, root):
    """Only accept known portable builds directly beneath the cache root."""
    if not re.fullmatch(r"[0-9a-f]{20}", folder.name):
        return False
    if not folder.is_dir() or folder.is_junction() or folder.is_symlink() or folder.resolve().parent != root:
        return False
    required = {"ap2", "DLLs", "Lib", "python.exe", "pythonw.exe", "python313.dll",
                "ap2-receiver.py", "receiver_ui.py", "fp_decrypt.py"}
    allowed = required | {"LICENSE.txt", "python3.dll", "vcruntime140_1.dll", "vcruntime140.dll",
                          "now_playing.py", "player_ui.py", "app_lifecycle.py", "language.py", "translations", "ui", "__pycache__"}
    return required <= {p.name for p in folder.iterdir()} <= allowed


def has_links(path):
    # Check cached Windows file attributes as we enumerate, without following reparse points.
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.stat(follow_symlinks=False).st_file_attributes & 0x400:
                return True
            if entry.is_dir(follow_symlinks=False) and has_links(entry.path):
                return True
    return False


def clean_cache(data, active, log):
    """Keep this version, the most recently extracted other version and live builds."""
    root = data / "runtime"
    if not root.is_dir() or root.is_junction() or root.is_symlink() or root.resolve() != root:
        return
    if not generated_runtime(active, root):
        return  # Never clean from the source checkout.
    builds = sorted((d for d in root.iterdir() if d != active and generated_runtime(d, root)),
                    key=lambda d: d.stat().st_ctime_ns, reverse=True)
    if len(builds) > 1:
        import psutil
        protected = {active, builds[0]}
        for proc in psutil.process_iter(["exe"]):
            if proc.info["exe"]:
                protected.add(Path(proc.info["exe"]).parent)
        for old in builds[1:]:
            try:
                if old in protected or not generated_runtime(old, root):
                    continue
                if has_links(old):
                    continue
                if not old.resolve().is_relative_to(root) or old.resolve().parent != root:
                    continue
                shutil.rmtree(old)
                log.info("Cache removed %s", old.name)
            except OSError:
                log.info("Cache retained %s", old.name)
    cutoff = time.time() - 86400
    for path in data.glob("playback-*.state*"):
        if not re.fullmatch(r"playback-[0-9a-f]{32}\.state(\.cover-[0-9a-f]{24}\.(jpg|png)|\.tmp|\.switch)?",path.name):
            continue
        try:
            if path.is_file() and not path.is_symlink() and path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            pass
