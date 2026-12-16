"""Local tests. No music service, sound device or iPhone is required."""

from contextlib import redirect_stdout
import http.client
import importlib.util
import io
import json
from pathlib import Path
import plistlib
import socket
import struct
import tempfile
from threading import Thread
import unittest

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from now_playing import MAX_BODY, NowPlaying, artwork_type, command_fields, dmap_fields


def tag(name, data):
    return struct.pack(">4sI", name, len(data)) + data


def cover(kind="PNG"):
    image = QImage(20, 20, QImage.Format.Format_RGB32)
    image.fill(0xFFBBCCDD)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buf, kind)
    return bytes(buf.data())


def command():
    info = {"kMRMediaRemoteNowPlayingInfoTitle": "Track 2",
            "kMRMediaRemoteNowPlayingInfoArtist": "Artist B",
            "kMRMediaRemoteNowPlayingInfoArtworkData": cover("JPEG")}
    return plistlib.dumps({"params": {"params": info}}, fmt=plistlib.FMT_BINARY)


class MetadataTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = NowPlaying(Path(temp.name) / "playback-test.state")
        self.now.start("127.0.0.1")
        self.messages = io.StringIO()
        self.enterContext(redirect_stdout(self.messages))

    def events(self):
        return [json.loads(line.split("\t", 1)[1]) for line in self.messages.getvalue().splitlines()
                if line.startswith("NOW_PLAYING\t")]

    def test_text(self):
        body = tag(b"mlit", tag(b"zzzz", b"x") + tag(b"minm", "Año\r\n☀".encode())
                   + tag(b"asaa", b"Album artist") + tag(b"asar", b"Artist A"))
        self.assertEqual(dmap_fields(body), {"title": "Año ☀", "artist": "Artist A"})
        self.assertEqual(dmap_fields(body[:-1]), {})
        self.assertEqual(dmap_fields(b"minm\xff\xff\xff\xff"), {})
        self.assertEqual(command_fields(b"bplist00invalid"), {})

    def test_images(self):
        self.assertEqual(artwork_type(cover("JPEG")), "jpg")
        self.assertEqual(artwork_type(cover()), "png")
        self.assertIsNone(artwork_type(b"text"))
        self.assertIsNone(artwork_type(cover()[:16] + b"\xff" * 8))

    def test_session(self):
        self.now.update("127.0.0.2", {"title": "Wrong sender"})
        self.assertFalse(self.events())
        self.now.update("127.0.0.1", command_fields(command()))
        self.now.update("127.0.0.1", command_fields(command()))
        self.assertEqual(len(self.events()), 1)
        first = Path(self.events()[0]["artwork"])
        self.assertEqual(first.read_bytes(), cover("JPEG"))
        self.now.update("127.0.0.1", {"artwork": cover()}, "19")
        self.now.update("127.0.0.1", {"title": "Next track"}, "19")
        second = Path(self.events()[-1]["artwork"])
        self.assertEqual(second.read_bytes(), cover())
        self.assertFalse(first.exists())
        self.assertEqual(self.events()[-1]["artist"], "")
        self.now.update("127.0.0.1", {"title": "No artwork"}, "25")
        self.assertFalse(second.exists())
        self.assertEqual(self.events()[-1]["artwork"], "")
        self.now.reset()
        self.assertEqual(self.events()[-1], dict(title="", artist="", artwork=""))

    def test_rtsp(self):
        spec = importlib.util.spec_from_file_location("receiver", Path(__file__).with_name("ap2-receiver.py"))
        receiver = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(receiver)
        with receiver.AP2Server(("127.0.0.1", 0), receiver.AP2Handler) as server:
            server.now_playing = self.now
            thread = Thread(target=server.serve_forever, daemon=True)
            server.managed = False
            thread.start()
            try:
                sock = socket.create_connection(server.server_address, timeout=4)
                with sock, sock.makefile("rb") as f:
                    def send(method, mime, body, size=None):
                        length = len(body) if size is None else size
                        sock.sendall((f"{method} RTSP/1.0\r\nCSeq: 1\r\nContent-Type: {mime}\r\n"
                                      f"Content-Length: {length}\r\n\r\n").encode() + body)
                        status = f.readline().split()[1]
                        http.client.parse_headers(f)
                        return status

                    text = tag(b"mlit", tag(b"minm", b"One") + tag(b"asar", b"Artist A"))
                    self.assertEqual(send("SET_PARAMETER /", "application/x-dmap-tagged", text), b"200")
                    self.assertEqual(self.events()[-1]["artist"], "Artist A")
                    self.assertEqual(send("SET_PARAMETER /", "image/png", cover()), b"200")
                    self.assertTrue(self.events()[-1]["artwork"].endswith(".png"))
                    self.assertEqual(send("POST /command", "application/x-apple-binary-plist", command()), b"200")
                    self.assertEqual(self.events()[-1]["title"], "Track 2")
                    self.assertEqual(send("SET_PARAMETER /", "image/jpeg", b"", MAX_BODY + 1), b"413")
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
