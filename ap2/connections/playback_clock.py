"""Clock tracking and pitch-preserving correction for realtime AirPlay streams."""
from fractions import Fraction
import logging
import time



log = logging.getLogger("OpenAirPlay.output")


class Tempo:
    """Use FFmpeg only during a correction. The normal path passes PCM through."""
    def __init__(self, rate, channels, sample_width=2):
        self.rate = rate
        self.channels = channels
        self.sample_width = sample_width
        self.format = "s32" if sample_width == 4 else "s16"
        self.width = sample_width * channels
        self.layout = "stereo" if channels == 2 else "mono"
        self.base = Fraction(1, rate)
        self.graph = None
        self.filter = None
        self.speed = 1.0
        self.frames_in = 0
        self.consumed = 0.0

    @property
    def delay(self):
        # Input decoded ahead of the audio actually handed to Windows.
        return max(0, self.frames_in - self.consumed) / self.rate

    def _pull(self):
        import av
        blocks = []
        while True:
            try:
                frame = self.graph.pull()
            except (av.error.BlockingIOError, av.error.EOFError):
                break
            self.consumed += frame.samples * self.speed
            blocks.append(bytes(frame.planes[0])[:frame.samples * self.width])
        return b"".join(blocks)

    def finish(self):
        if self.graph is None:
            return b""
        self.graph.push(None)
        tail = self._pull()
        self.__init__(self.rate, self.channels, self.sample_width)
        return tail

    def render(self, pcm, speed):
        if speed == 1.0:
            return self.finish() + pcm
        import av
        tail = self.finish() if self.speed != speed and self.graph is not None else b""
        if self.graph is None:
            graph = av.filter.Graph()
            source = graph.add_abuffer(sample_rate=self.rate, format=self.format,
                                       layout=self.layout, time_base=self.base)
            self.filter = graph.add("atempo", str(speed))
            graph.link_nodes(source, self.filter, graph.add("abuffersink"))
            graph.configure()
            self.graph = graph
        self.speed = speed
        frame = av.AudioFrame(format=self.format, layout=self.layout, samples=len(pcm)//self.width)
        frame.sample_rate = self.rate
        frame.time_base = self.base
        frame.pts = self.frames_in
        frame.planes[0].update(pcm)
        self.frames_in += frame.samples
        self.graph.push(frame)
        return tail + self._pull()


class PlaybackClock:
    """Positive error means the PC is early. Negative means it is late."""
    def __init__(self, rate):
        self.rate = rate
        self.reset()

    def reset(self):
        self.check_at = 0
        self.speed = 1.0
        self.filtered = None
        self.large = None
        self.last_log = 0

    def update(self, sync, timestamp, output_delay, now=None):
        now = time.monotonic() if now is None else now
        if now < self.check_at:
            return self.speed, 0.0
        self.check_at = now + 0.25
        if not sync or not 0 <= now - sync[1] <= 3:
            if self.filtered is not None:
                log.info("Sync reference expired, restoring normal tempo")
                self.reset()
            return 1.0, 0.0
        reference, arrival, _ = sync
        delta = ((timestamp - reference + 0x80000000) & 0xffffffff) - 0x80000000
        error = arrival + delta / self.rate - now - output_delay
        if abs(error) > 3:
            self.reset()
            return 1.0, 0.0
        self.filtered = error if self.filtered is None else 0.65 * self.filtered + 0.35 * error
        if abs(error) > 0.300:
            # Never make a discontinuous correction on a single network outlier.
            if self.large and arrival > self.large[0] and error * self.large[1] > 0:
                log.info("Resync confirmed: %+.0f ms", error * 1000)
                self.reset()
                return 1.0, error
            self.large = (arrival, error)
        else:
            self.large = None

        drift = self.filtered
        # Engage at 20 ms and settle inside 14 ms to avoid oscillation.
        if abs(drift) <= (0.020 if self.speed == 1.0 else 0.014):
            target = 1.0
        elif abs(drift) <= 0.100:
            target = 1.0 - drift * 0.10
        else:
            target = 1.0 - max(-0.025, min(0.025, drift * 0.10))
        # Quantize to prevent network jitter from reconfiguring every block.
        target = round(target * 400) / 400
        # Ramp by at most 0.25 percentage points per check.
        self.speed = round(self.speed + max(-0.0025, min(0.0025, target - self.speed)), 5)
        if now - self.last_log >= 2:
            log.info("Tracking: error %+.1f ms, filtered %+.1f ms, tempo %.5f",
                     error * 1000, drift * 1000, self.speed)
            self.last_log = now
        return self.speed, 0.0
