import math
from array import array
from pathlib import Path
from uuid import uuid4
import time
from unittest import TestCase
from unittest.mock import Mock

from ap2.connections.audio import Audio
from ap2.connections.spectrum import Spectrum, SpectrumFeed, open_meter, read_meter


def tone(hz, rate, channels, width):
    peak = (1 << (width * 8 - 2))
    values = array("i" if width == 4 else "h")
    for i in range(Spectrum.size):
        sample = round(peak * math.sin(2 * math.pi * hz * i / rate))
        values.append(sample)
        if channels == 2:
            values.append(-sample)
    return values.tobytes()


class TestSpectrum(TestCase):
    def test_tones_and_silence(self):
        for rate, channels, width in [(44100, 2, 2), (48000, 2, 4), (44100, 1, 2)]:
            fft = Spectrum(rate, channels, width)
            self.assertEqual(fft.levels(bytes(fft.byte_count)), [0] * 7)
            for expected, hz in enumerate((65, 175, 365, 900, 2000, 4800, 12000)):
                levels = fft.levels(tone(hz, rate, channels, width))
                self.assertEqual(levels.index(max(levels)), expected)
                self.assertAlmostEqual(max(levels), 0.85, places=2)

    def test_feed_keeps_audio_unchanged(self):
        audio = Audio.__new__(Audio)
        audio.next_device_check = math.inf
        audio.fade_remaining = 0
        audio.audio_reported = True
        audio.channel_count = 2
        audio.sample_width = 4
        audio.output_bits = 24
        audio.sink = Mock()
        audio.spectrum = Mock()
        pcm = tone(445, 48000, 2, 4)
        audio.write_pcm(pcm)
        audio.sink.write.assert_called_once_with(Audio.pack_pcm(pcm, 4, 24))
        audio.spectrum.submit.assert_called_once_with(pcm)

    def test_feed_toggle(self):
        data = tone(2000, 44100, 2, 2)
        notice = Path("OpenAirPlay") / f"playback-{uuid4().hex}.state"
        meter = open_meter(notice, create=True)
        self.addCleanup(meter.unlink)
        self.addCleanup(meter.close)
        feed = SpectrumFeed(str(notice), 44100, 2, 2)
        feed.start()
        try:
            feed.submit(data)
            self.assertEqual(read_meter(meter), [0.0] * 7)
            meter.buf[15] = 1
            deadline = time.monotonic() + 2
            while not any(meter.buf[:8]) and time.monotonic() < deadline:
                for offset in range(0, len(data), 352*4):
                    feed.submit(data[offset:offset + 352*4])
                time.sleep(0.02)
            values = read_meter(meter)
            self.assertEqual(len(values), 7)
            self.assertEqual(values.index(max(values)), 4)
            self.assertAlmostEqual(max(values), 0.85, places=2)
            self.assertEqual(meter.buf[15], 1)
            meter.buf[15] = 0
            deadline = time.monotonic() + 2
            while feed.enabled and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertFalse(feed.enabled)
            feed.submit(data)
            self.assertFalse(feed.blocks)
            meter.buf[:8] = (time.monotonic_ns() - 251_000_000).to_bytes(8, "little")
            self.assertEqual(read_meter(meter), [0.0] * 7)
        finally:
            feed.stopped.set()
            feed.join(timeout=1)
        self.assertFalse(feed.is_alive())

    def test_no_ui(self):
        feed = SpectrumFeed(uuid4().hex, 44100, 2, 2)
        feed.start()
        feed.join(timeout=1)
        self.assertFalse(feed.is_alive())
        self.assertFalse(feed.enabled)
