"""A read-only spectrum of the decoded PCM, sampled only for the visible player."""
from collections import deque
from cmath import exp
from math import ceil, cos, log10, pi
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path
from struct import Struct
import threading
import time


# The UI owns the final byte. The audio worker writes only the first 15 bytes.
_FRAME = Struct("<Q7B")


def open_meter(notice, create=False):
    name = "OpenAirPlay-" + Path(notice).name
    return SharedMemory(name=name, create=create, size=16 if create else 0)


def read_meter(memory):
    stamp, *bands = _FRAME.unpack_from(memory.buf)
    if not stamp or not 0 <= time.monotonic_ns() - stamp <= 250_000_000:
        return [0.0] * 7
    return [level / 255 for level in bands]


class Spectrum:
    """One FFT for both channels, using the imaginary part for the right channel."""
    size = 2048
    edges = (20, 100, 250, 500, 1200, 3000, 7000, 20000)

    def __init__(self, rate, channels, width):
        self.channels = channels
        self.fmt = "i" if width == 4 else "h"
        n = self.size
        self.byte_count = n * channels * width
        bins = [min(n // 2, ceil(freq * n / rate)) for freq in self.edges]
        self.bands = [range(a, b) for a, b in zip(bins, bins[1:])]
        # Hann window, normalized for PCM amplitude and FFT energy.
        gain = 1 / ((1 << (8 * width - 1)) * n * (channels * 3 / 8) ** 0.5)
        self.window = [(0.5 - 0.5 * cos(2*pi*i/n)) * gain for i in range(n)]
        bits = n.bit_length() - 1
        self.order = [int(f"{i:0{bits}b}"[::-1], 2) for i in range(n)]
        self.stages = [[exp(-1j*pi*i/half) for i in range(half)]
                       for half in (1 << s for s in range(bits))]

    def levels(self, pcm):
        samples = memoryview(pcm).cast(self.fmt)
        if self.channels == 2:
            data = [complex(samples[2*i], samples[2*i+1]) * self.window[i] for i in self.order]
        else:
            data = [samples[i] * self.window[i] for i in self.order]
        for roots in self.stages:
            half = len(roots)
            for base in range(0, self.size, 2 * half):
                for j, root in enumerate(roots):
                    a = base + j
                    b = a + half
                    u, v = data[a], data[b] * root
                    data[a], data[b] = u + v, u - v
        result = []
        for band in self.bands:
            # Sum symmetric bins so out-of-phase stereo still contributes.
            power = sum(abs(data[k])**2 + abs(data[-k])**2 for k in band)
            db = 10 * log10(max(1e-6, power))
            result.append(min(1.0, 1 + db / 60))
        return result


class SpectrumFeed(threading.Thread):
    """Drop older packets if a redraw runs late. Never wait in the audio thread."""
    def __init__(self, notice, rate, channels, width):
        super().__init__(name="PCM spectrum", daemon=True)
        self.notice = notice
        self.format = rate, channels, width
        self.blocks = deque(maxlen=16)
        self.enabled = False
        self.stopped = threading.Event()

    def submit(self, pcm):
        if self.enabled:
            self.blocks.append(pcm)

    def run(self):
        try:
            meter = open_meter(self.notice)
        except OSError:
            # The standalone receiver runs without the UI.
            return
        try:
            self._publish(meter)
        finally:
            self.enabled = False
            meter.close()

    def _publish(self, meter):
        fft = None
        previous = b""
        while not self.stopped.is_set():
            self.enabled = bool(meter.buf[15])
            if not self.enabled:
                self.blocks.clear()
                previous = b""
            elif self.blocks:
                if fft is None:
                    fft = Spectrum(*self.format)
                chunks = [self.blocks.popleft() for _ in range(len(self.blocks))]
                previous = (previous + b"".join(chunks))[-fft.byte_count:]
                if len(previous) == fft.byte_count:
                    values = [round(level * 255) for level in fft.levels(previous)]
                    meter.buf[:15] = _FRAME.pack(time.monotonic_ns(), *values)
            self.stopped.wait(0.04 if self.enabled else 0.15)
