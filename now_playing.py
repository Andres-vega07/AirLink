"""AirPlay track notifications. The GUI receives text and a local artwork path."""

import hashlib
import json
import os
from pathlib import Path
import plistlib
import struct
import tempfile
from threading import RLock


MAX_BODY = 8 * 1024 * 1024
MAX_DMAP = 512 * 1024


def clean(value):
    if isinstance(value, bytes):
        value = value[:1024].decode("utf-8", "replace")
    if not isinstance(value, str):
        return ""
    return " ".join(value[:1024].replace("\0", "").split())[:256]


def dmap_fields(body):
    """Each DMAP field has a four-byte tag, a big-endian size and a value."""
    if len(body) > MAX_DMAP:
        return {}
    values = {}
    pending = [(0, len(body))]
    budget = 2048
    while pending:
        pos, end = pending.pop()
        while pos < end:
            if end - pos < 8 or not budget:
                return {}
            budget -= 1
            tag, size = struct.unpack_from(">4sI", body, pos)
            pos += 8
            if size > end - pos:
                return {}
            if tag in (b"mlit", b"mlcl", b"mdcl", b"cmst"):
                pending.append((pos, pos + size))
            elif tag in (b"minm", b"asar", b"asaa", b"cann", b"cana"):
                values[tag] = clean(body[pos:pos + min(size, 1024)])
            pos += size
    result = {}
    for tag, field in ((b"minm", "title"), (b"cann", "title"), (b"asar", "artist"),
                       (b"cana", "artist"), (b"asaa", "artist")):
        if tag in values and not result.get(field):
            result[field] = values[tag]
    return result


def command_fields(body):
    """Read the nested now-playing parameters in iOS /command messages."""
    if len(body) > MAX_BODY or not body.startswith(b"bplist00"):
        return {}
    try:
        params = plistlib.loads(body, fmt=plistlib.FMT_BINARY)
    except (plistlib.InvalidFileException, ValueError, OverflowError, RecursionError):
        return {}
    fields = {}
    prefix = "kMRMediaRemoteNowPlayingInfo"
    for _ in range(3):
        if not isinstance(params, dict):
            break
        for key, field in (("Title", "title"), ("Artist", "artist"), ("ArtworkData", "artwork")):
            if prefix + key in params:
                value = params[prefix + key]
                if field == "artwork":
                    if isinstance(value, bytes):
                        fields[field] = value
                else:
                    fields[field] = clean(value)
        params = params.get("params")
    return fields


def artwork_type(data):
    """Only allow bounded PNG or JPEG pictures. The GUI decodes the image."""
    if len(data) > MAX_BODY:
        return None
    if len(data) >= 24 and data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"):
        width, height = struct.unpack_from(">II", data, 16)
        extension = "png"
    elif data.startswith(b"\xff\xd8"):
        pos = 2
        for _ in range(256):
            if pos + 4 > len(data) or data[pos] != 255:
                return None
            code = data[pos + 1]
            if code == 255:
                pos += 1
                continue
            size = int.from_bytes(data[pos + 2:pos + 4], "big")
            if size < 2 or pos + 2 + size > len(data):
                return None
            if code in (0xC0, 0xC1, 0xC2) and size >= 8:
                height, width = struct.unpack_from(">HH", data, pos + 5)
                extension = "jpg"
                break
            pos += 2 + size
        else:
            return None
    else:
        return None
    if 0 < width <= 4096 and 0 < height <= 4096:
        return extension
    return None


class NowPlaying:
    def __init__(self, notice):
        self.notice = Path(notice).absolute() if notice else None
        self.lock = RLock()
        self.sender = None
        self.title = self.artist = self.artwork = ""
        self.art_time = None

    def start(self, sender):
        with self.lock:
            if self.sender != sender:
                self.reset()
                self.sender = sender

    def reset(self):
        with self.lock:
            self.sender = None
            self.art_time = None
            self._publish("", "", "")

    def _save(self, data):
        extension = artwork_type(data)
        if not extension:
            return ""
        digest = hashlib.sha256(data).hexdigest()[:24]
        target = self.notice.with_name(f"{self.notice.name}.cover-{digest}.{extension}")
        if str(target) != self.artwork:
            # Finish the write before publishing a new path to the QML image cache.
            f = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
            try:
                with f:
                    f.write(data)
                os.replace(f.name, target)
            finally:
                Path(f.name).unlink(missing_ok=True)
        return str(target)

    def update(self, sender, fields, rtptime=None):
        with self.lock:
            if not self.notice or not fields or self.sender != sender:
                return
            title = fields.get("title", self.title)
            artist = fields.get("artist", "" if title != self.title else self.artist)
            artwork = self.artwork
            if "artwork" in fields:
                try:
                    artwork = self._save(fields["artwork"])
                except OSError:
                    artwork = ""
                self.art_time = rtptime
            elif self.title and (title != self.title or (self.artist and artist != self.artist)):
                # Artwork can arrive before text for the same RTP timestamp.
                if not rtptime or self.art_time != rtptime:
                    artwork = ""
                    self.art_time = None
            self._publish(title, artist, artwork)

    def _publish(self, title, artist, artwork):
        if (title, artist, artwork) == (self.title, self.artist, self.artwork):
            return
        old = self.artwork
        self.title, self.artist, self.artwork = title, artist, artwork
        payload = json.dumps(dict(title=title, artist=artist, artwork=artwork))
        print("NOW_PLAYING\t" + payload + "\n", end="", flush=True)
        if old and old != artwork:
            try:
                Path(old).unlink(missing_ok=True)
            except OSError:
                pass  # Windows may still be decoding the previous artwork.
