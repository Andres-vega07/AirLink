import os
import logging
import socket
import multiprocessing
import enum
import threading
import time

from Crypto.Cipher import ChaCha20_Poly1305
from Crypto.Cipher import AES
from collections import deque
from array import array
from operator import add
from functools import reduce


from ..utils import get_file_logger, get_screen_logger, get_free_socket
from .playback_clock import PlaybackClock, Tempo
from .spectrum import SpectrumFeed


class RTP:
    def __init__(self, data):
        self.version = (data[0] & 0b11000000) >> 6
        self.padding = (data[0] & 0b00100000) >> 5
        self.extension = (data[0] & 0b00010000) >> 4
        self.csrc_count = data[0] & 0b00001111

        self.timestamp = int.from_bytes(data[4:8], byteorder='big')
        self.ssrc = int.from_bytes(data[8:12], byteorder='big')

        self.nonce = data[-8:]
        self.tag = data[-24:-8]
        self.aad = data[4:12]
        self.payload = data[12:-24]
        self.legacy_payload = data[12:]


class RTP_REALTIME(RTP):
    def __init__(self, data):
        super(RTP_REALTIME, self).__init__(data)
        self.payload_type = data[1] & 0b01111111
        self.marker = (data[1] & 0b10000000) >> 7
        self.sequence_no = int.from_bytes(data[2:4], byteorder='big')
        self.hasredundancy = False
        """ Welcome to airplay redundancy. 0 to 7 blocks/frames opportunistically
        prepend the current audio frame, together forming the (encrypted) payload,
        when space comprising the difference between packet MTU and current audio
        frame is available. Redundancy is extra copies of earlier audio frames.

        Passages with low dynamic range i.e. quieter passages which losslessly
        compress better get more redundancy, up to an observed max of 8 blocks
        (7 redundant previous frames, plus 1 current, in this order).
        Passages with high dynamic range, get less to none. This assumes ALAC.
        Activate feature bit 61 for the sender to use redundancy.
        This works with or without buffered audio (bit 40+41).
        """
        """ header block from RFC2198 with ordinal bits:
                           1                   2                   3
         1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |F|block PT 7bit|  timestamp offset 14bits  |block length 10bits|
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

        F (1 bit): First bit. 1 indicates whether another header block
           follows. 0 if this is the last header block.

        block PT (7 bits): RTP payload type for this corresponding block.

        if F is 1:
        timestamp (TS) offset (14 bits): Unsigned offset of this block TS
           relative to pkt header TS. Unsigned means redundant data must
           be sent after the primary data, ∴ subtracted from current TS
           to determine the data TS for which this block is the redundancy.

        block length (10 bits): byte length of the corresponding data
           block excluding header.

        if F is 0: payload commences after block PT.
        Ex RTP:
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |V=2|P|X| CC=0  |M|      PT     |   sequence number of primary  |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |              timestamp  of primary encoding                   |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |           synchronization source (SSRC) identifier            |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

        Then for example:
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |0|    0x60 / 96| payload (current, not to scale)               |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

        or:
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |1|    0x60 / 96|   352  (1 pkt ago, r-1)   |           size    |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |0|    0x60 / 96| payload (r-1 + current, not to scale)         |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

        or:
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |1|    0x60 / 96|   352  (1 pkt ago, r-1)   |           size    |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |1|    0x60 / 96|   704  (2 pkts ago r-2)   |           size    |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |1|    0x60 / 96|  1056  (3 pkts ago, r-3)  |           size    |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |1|    0x60 / 96|  ....  (X pkts ago, r-X)  |           size    |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |1|    0x60 / 96|  2464  (7 pkts ago, r-7)  |           size    |
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        |0|    0x60 / 96| payload (r-1 + r-2 + r-3 + r-X + .. + current)|
        +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
        """
        if self.payload_type == 97:
            self.block_list = []
            fbit = 1
            i = 0
            try:
                while fbit:
                    extra_hdr = data[12 + (i * 4):16 + (i * 4)]
                    fbit = extra_hdr[0] & 0b10000000
                    block_pt = extra_hdr[0] & 0x7F
                    if fbit:
                        self.hasredundancy = True
                        ts_offset = (int.from_bytes(extra_hdr[1:3], byteorder='big') & 0x3FFC) >> 2
                        block_length = int.from_bytes(extra_hdr[2:4], byteorder='big') & 0x3FF
                        self.block_list.append((block_pt, ts_offset, block_length))
                        # ts_offset increment is spf, e.g. 352
                    else:
                        # Can be zero headers, but 1 F+PT byte
                        self.payload = data[12 + (i * 4) + 1:-24]
                        break
                    i += 1
            except IndexError as e:
                # pkt was probably not one with redundancy. Corrupt?
                pass


class RTP_BUFFERED(RTP):
    def __init__(self, data):
        super(RTP_BUFFERED, self).__init__(data)
        self.payload_type = 0
        self.marker = 0
        self.sequence_no = int.from_bytes(b'\0' + data[1:4], byteorder='big')


class BufferedPackets:
    """TCP preserves order. Keep only one queue, even across a seek."""
    def __init__(self, size):
        self.queue = deque(maxlen=size)
        self.lock = threading.Lock()

    def append(self, packet):
        with self.lock:
            self.queue.append(packet)

    def pop(self):
        with self.lock:
            return self.queue.popleft() if self.queue else None

    def is_empty(self):
        return not self.queue

    def clear(self):
        with self.lock:
            self.queue.clear()

    def flush(self, until, ts=False):
        modulus = 1 << (32 if ts else 24)
        with self.lock:
            self.queue = deque((p for p in self.queue
                                if ((p.timestamp if ts else p.sequence_no) - until) % modulus < modulus // 2),
                               maxlen=self.queue.maxlen)


class RTPRealtimeBuffer:
    """UDP packets indexed by sequence number. Handles wrap, reordering and seeks."""
    def __init__(self, rate, spf):
        self.target = max(1, (rate + 2 * spf - 1) // (2 * spf))  # 500 ms, rounded up
        self.capacity = max(16, self.target * 8)
        self.rate = rate
        self.sync = None
        self.output_delay = 0.0
        self.start_deadline = None
        self.ready = threading.Condition()
        self.pending = {}
        self.next_seq = None
        self.last_seq = None
        self.playing = False
        self.locked = False
        self.restart = True
        self.last_arrival = 0

    @staticmethod
    def distance(a, b):
        return ((a - b + 32768) & 65535) - 32768

    def synchronize(self, reference, current, received_at):
        # First RTP field is the sample due at the sync instant. Second is
        # the sender's current sample. Use local monotonic time across processes.
        latency = (current - reference) & 0xffffffff
        if 0 < latency <= self.rate * 3:
            with self.ready:
                self.sync = (reference, received_at, latency)
                self.ready.notify()

    def deadline(self, timestamp, now):
        if not self.sync:
            return None
        reference, arrival, latency = self.sync
        if not 0 <= now - arrival <= 3:
            return None
        frames = ((timestamp - reference + 0x80000000) & 0xffffffff) - 0x80000000
        due = arrival + frames / self.rate - self.output_delay
        return due if now - 0.5 <= due <= now + 3 else None

    def flush(self, until):
        with self.ready:
            self.next_seq = until & 65535
            self.pending = {n: p for n, p in self.pending.items()
                            if 0 <= self.distance(n, self.next_seq) < self.capacity}
            self.last_seq = max(self.pending, key=lambda n: self.distance(n, self.next_seq), default=None)
            self.locked = self.restart = True
            self.start_deadline = None
            self.playing = False
            self.ready.notify()

    def realign(self, error, spf):
        """Re-arm timed start. Skip late packets only if the reserve permits it."""
        with self.ready:
            if error < 0:
                available = max(0, len(self.pending) - self.target)
                count = min(available, round(-error * self.rate / spf))
                if not count:
                    return False
                self.flush(self.next_seq + count)
            else:
                self.playing = False
                self.restart = True
                self.start_deadline = None
            return True

    def append(self, packet):
        n = packet.sequence_no
        with self.ready:
            if n in self.pending:
                return
            if self.next_seq is None:
                self.next_seq = n
            ahead = self.distance(n, self.next_seq)
            if ahead < 0:
                if self.locked or ahead <= -self.target:
                    return
                self.next_seq = n
            elif ahead >= self.capacity:
                # Resynchronise after a long interruption instead of playing stale data.
                self.pending.clear()
                self.next_seq = n
                self.last_seq = None
                self.playing = False
                self.restart = True
                self.start_deadline = None
            self.pending[n] = packet
            self.last_arrival = time.monotonic()
            gap = None
            if self.last_seq is not None:
                jump = self.distance(n, self.last_seq)
                if 1 < jump <= 64:
                    gap = ((self.last_seq + 1) & 65535, jump - 1)
            if self.last_seq is None or self.distance(n, self.last_seq) > 0:
                self.last_seq = n
            self.ready.notify()
            return gap

    def take(self):
        with self.ready:
            if not self.pending or (not self.playing and len(self.pending) < self.target
                                    and time.monotonic() - self.last_arrival < 0.5):
                self.ready.wait(0.015)
                return None
            if not self.playing and self.next_seq not in self.pending:
                self.next_seq = min(self.pending, key=lambda n: self.distance(n, self.next_seq))
            if not self.playing:
                now = time.monotonic()
                if self.start_deadline is None:
                    self.start_deadline = self.deadline(self.pending[self.next_seq].timestamp, now)
                    logger = logging.getLogger("OpenAirPlay.output")
                    if self.start_deadline is None:
                        logger.info("Start without valid sync, using prebuffer")
                    else:
                        logger.info("Sync: sender %.0f ms, output %.0f ms, extra wait %.0f ms",
                                    1000 * self.sync[2] / self.rate, 1000 * self.output_delay,
                                    1000 * max(0, self.start_deadline - now))
                if self.start_deadline is not None and self.start_deadline > now:
                    # Let FLUSH interrupt this wait. The receiver keeps collecting packets.
                    self.ready.wait(min(0.015, self.start_deadline - now))
                    return None
                self.start_deadline = None
            self.playing = self.locked = True
            packet = self.pending.pop(self.next_seq, None)
            self.next_seq = (self.next_seq + 1) & 65535
            restart, self.restart = self.restart, False
            if not self.pending:
                self.playing = False
                self.restart = True
            return packet, restart


class AirplayAudFmt(enum.Enum):
    PCM_8000_16_1 = 1 << 2
    PCM_8000_16_2 = 1 << 3
    PCM_16000_16_1 = 1 << 4
    PCM_16000_16_2 = 1 << 5
    PCM_24000_16_1 = 1 << 6
    PCM_24000_16_2 = 1 << 7
    PCM_32000_16_1 = 1 << 8
    PCM_32000_16_2 = 1 << 9
    PCM_44100_16_1 = 1 << 10
    PCM_44100_16_2 = 1 << 11
    PCM_44100_24_1 = 1 << 12
    PCM_44100_24_2 = 1 << 13
    PCM_48000_16_1 = 1 << 14
    PCM_48000_16_2 = 1 << 15
    PCM_48000_24_1 = 1 << 16
    PCM_48000_24_2 = 1 << 17
    ALAC_44100_16_2 = 1 << 18
    ALAC_44100_24_2 = 1 << 19
    ALAC_48000_16_2 = 1 << 20
    ALAC_48000_24_2 = 1 << 21
    AAC_LC_44100_2 = 1 << 22
    AAC_LC_48000_2 = 1 << 23
    AAC_ELD_44100_2 = 1 << 24
    AAC_ELD_48000_2 = 1 << 25
    AAC_ELD_16000_1 = 1 << 26
    AAC_ELD_24000_1 = 1 << 27
    OPUS_16000_1 = 1 << 28
    OPUS_24000_1 = 1 << 29
    OPUS_48000_1 = 1 << 30
    AAC_ELD_44100_1 = 1 << 31
    AAC_ELD_48000_1 = 1 << 32


class AudioSetup:
    def __init__(self, sr, ss, cc, codec_tag, ver=0, spf=352, compat_ver=0,
                 hist_mult=40, init_hist=10, rice_lmt=14, max_run=255, mcfs=0, abr=0):
        x = bytes()  # a 36-byte QuickTime atom passed through as extradata
        x += (36).to_bytes(4, byteorder='big')             # 32 bits  atom size
        x += (codec_tag).encode()                          # 32 bits  tag ('alac')
        x += int(ver).to_bytes(4, byteorder='big')         # 32 bits  tag version (0)
        x += int(spf).to_bytes(4, byteorder='big')         # 32 bits  samples per frame
        x += int(compat_ver).to_bytes(1, byteorder='big')  # 8 bits  compatible version   (0)
        x += int(ss).to_bytes(1, byteorder='big')          # 8 bits  sample size
        x += int(hist_mult).to_bytes(1, byteorder='big')   # 8 bits  history mult         (40)
        x += int(init_hist).to_bytes(1, byteorder='big')   # 8 bits  initial history      (10)
        x += int(rice_lmt).to_bytes(1, byteorder='big')    # 8 bits  rice param limit     (14)
        x += int(cc).to_bytes(1, byteorder='big')          # 8 bits  channels
        x += int(max_run).to_bytes(2, byteorder='big')     # 16 bits  maxRun               (255)
        x += int(mcfs).to_bytes(4, byteorder='big')        # 32 bits  max coded frame size (0 means unknown)
        x += int(abr).to_bytes(4, byteorder='big')         # 32 bits  average bitrate      (0 means unknown)
        x += int(sr).to_bytes(4, byteorder='big')          # 32 bits  samplerate
        self.extradata = x
        self.sr = sr
        self.ss = ss
        self.cc = cc
        self.spf = spf

    def get_extra_data(self):
        return self.extradata


class Audio:
    spectrum = None

    @staticmethod
    def set_audio_params(self, audio_format):
        fmt = AirplayAudFmt(audio_format)
        self.af = str(fmt)
        fields = fmt.name.split("_")
        self.channel_count = int(fields[-1])
        if fields[0] in ("PCM", "ALAC"):
            self.sample_rate = int(fields[-3])
            self.sample_size = int(fields[-2])
        else:
            self.sample_rate = int(fields[-2])
            self.sample_size = 16

        self.audio_screen_logger.info(f"Negotiated audio format: {AirplayAudFmt(audio_format)}, {self.sample_rate} Hz, {self.sample_size}-bit, {self.channel_count} channel(s)")

    def __init__(
            self,
            addr,
            session_key, session_iv=None,
            audio_format=None, buff_size=None,
            spf=1024,
            streamtype=0,
            control_conns=None,
            isDebug=False,
            aud_params: AudioSetup = None,
    ):
        self.isDebug = isDebug
        self.addr = addr
        loglevel = 'DEBUG' if self.isDebug else 'INFO'
        self.audio_file_logger = get_file_logger("Audio.debug", level="DEBUG")
        self.audio_screen_logger = get_screen_logger(self.__class__.__name__, level=loglevel)

        self.audio_format = audio_format
        self.audio_params = aud_params
        self.spf = spf
        self.streamtype = streamtype
        self.session_key = session_key
        self.session_iv = session_iv
        self.control_conns = control_conns
        sk_len = len(session_key)
        self.key_and_iv = sk_len in (16, 24, 32) and session_iv is not None and len(session_iv) == 16
        self.set_audio_params(self, audio_format)

        """ variables we get via RTCP from Control class """
        self.senderRtpTimestamp, self.playAtRtpTimestamp = None, None
        self.remoteClockMonotonic_ts, self.remoteClockId = None, None

    def open_device(self):
        import pyaudio
        self.pa = pyaudio.PyAudio()
        device = self.pa.get_default_output_device_info()
        self.output_device_name = device["name"]
        for bits in ((24, 16) if self.sample_size == 24 else (16,)):
            try:
                self.sink = self.pa.open(format=self.pa.get_format_from_width(bits // 8),
                                         channels=self.channel_count, rate=self.sample_rate,
                                         output=True, output_device_index=device["index"],
                                         frames_per_buffer=512)
                self.output_bits = bits
                break
            except (OSError, ValueError):
                if bits == 16:
                    raise
        delay = self.sink.get_output_latency()
        self.sample_delay = delay + device['defaultLowOutputLatency'] + 0.002
        if isinstance(self.rtp_buffer, RTPRealtimeBuffer):
            self.rtp_buffer.output_delay = delay
        self.audio_reported = False
        self.reset_fade()
        logging.getLogger("OpenAirPlay.output").info("Windows PCM %d Hz, %d bits", self.sample_rate, self.output_bits)

    def reopen_device(self):
        for close in (self.sink.close, self.pa.terminate):
            try:
                close()
            except OSError:
                pass
        self.open_device()

    def init_audio_sink(self):
        import av
        self.packet_type = av.packet.Packet
        self.sample_width = 4 if self.sample_size == 24 else 2
        self.switch_file = os.environ.get("OPENAIRPLAY_PLAYBACK_NOTICE", "") + ".switch"
        self.next_device_check = 0
        self.open_device()
        ed = None
        if "ALAC" in self.af:
            ed = AudioSetup(codec_tag="alac", sr=self.sample_rate, ss=self.sample_size,
                            cc=self.channel_count, spf=self.spf).get_extra_data()

        if self.audio_params:
            ed = self.audio_params.get_extra_data()

        if 'ALAC' in self.af:
            self.codec = av.codec.Codec('alac', 'r')
        elif'AAC' in self.af:
            self.codec = av.codec.Codec('aac', 'r')
        elif'OPUS' in self.af:
            self.codec = av.codec.Codec('opus', 'r')
        # PCM
        elif'PCM' and '_16_' in self.af:
            self.codec = av.codec.Codec('pcm_s16le_planar', 'r')
        elif'PCM' and '_24_' in self.af:
            self.codec = av.codec.Codec('pcm_s24le', 'r')

        """
        #It seems that these are not required.
        if  'ELD'   in self.af:
            codecLatencySec = (2017 / self.sample_rate)
        elif'AAC_LC' in self.af:
            codecLatencySec = (2624 / self.sample_rate)
        codecLatencySec = 0
        self.audio_screen_logger.debug(f'codecLatencySec: {codecLatencySec}')
        """

        if self.codec is not None:
            self.codecContext = av.codec.CodecContext.create(self.codec)
            self.codecContext.sample_rate = self.sample_rate
            self.codecContext.layout = 'mono' if self.channel_count == 1 else 'stereo'
            self.codecContext.format = av.AudioFormat('s32p' if self.sample_size == 24 else 's16p')
        if ed is not None:
            self.codecContext.extradata = ed

        self.resampler = av.AudioResampler(
            format='s32' if self.sample_width == 4 else 's16',
            layout='mono' if self.channel_count == 1 else 'stereo',
            rate=self.sample_rate,
        )

    def reset_fade(self):
        self.fade_remaining = self.fade_length = max(1, self.sample_rate * 12 // 1000)

    def fade_in(self, audio):
        if not self.fade_remaining or not any(audio):
            return audio
        samples = array("i" if getattr(self, "sample_width", 2) == 4 else "h", audio)
        for i in range(0, len(samples), self.channel_count):
            if not self.fade_remaining:
                break
            if self.fade_remaining == self.fade_length and not any(samples[i:i+self.channel_count]):
                continue
            gain = 1 - self.fade_remaining / self.fade_length
            for ch in range(self.channel_count):
                samples[i+ch] = round(samples[i+ch] * gain)
            self.fade_remaining -= 1
        return samples.tobytes()

    @staticmethod
    def pack_pcm(audio, width, bits):
        # FFmpeg stores signed 24-bit samples in the upper 24 bits of s32le.
        if width != 4:
            return audio
        if bits == 16:
            out = bytearray(len(audio) // 2)
            out[::2], out[1::2] = audio[2::4], audio[3::4]
        else:
            out = bytearray(len(audio) // 4 * 3)
            out[::3], out[1::3], out[2::3] = audio[1::4], audio[2::4], audio[3::4]
        return bytes(out)

    def write_pcm(self, audio):
        if time.monotonic() >= self.next_device_check:
            self.next_device_check = time.monotonic() + 0.5
            if self.switch_file != ".switch" and os.path.isfile(self.switch_file):
                try:
                    os.unlink(self.switch_file)
                except OSError:
                    pass
                self.reopen_device()
        audio = self.fade_in(audio)
        try:
            self.sink.write(self.pack_pcm(audio, self.sample_width, self.output_bits))
        except OSError:
            self.reopen_device()
            audio = self.fade_in(audio)
            self.sink.write(self.pack_pcm(audio, self.sample_width, self.output_bits))
        if self.spectrum is not None:
            self.spectrum.submit(audio)
        if not self.audio_reported and any(audio):
            self.audio_reported = True
            logging.getLogger("OpenAirPlay.output").info("Non-silent PCM written")
            self.audio_screen_logger.info("PCM_OUTPUT_ACTIVE")
            notice = os.environ.get("OPENAIRPLAY_PLAYBACK_NOTICE")
            if notice:
                try:
                    with open(notice + ".tmp", "wb") as handle:
                        handle.write(f"PCM_OUTPUT_ACTIVE\t{self.output_device_name}\t{self.received}\t{self.sample_rate}\t{self.output_bits}\t{self.channel_count}".encode("utf-8"))
                    os.replace(notice + ".tmp", notice)
                except OSError:
                    pass

    def fade_out(self, audio):
        samples = array("i" if getattr(self, "sample_width", 2) == 4 else "h", audio)
        count = min(self.fade_length, len(samples) // self.channel_count)
        for i in range(count):
            gain = i / count
            for ch in range(self.channel_count):
                pos = -(i + 1) * self.channel_count + ch
                samples[pos] = round(samples[pos] * gain)
        return samples.tobytes()

    def decrypt(self, rtp):
        data = b''
        if self.key_and_iv:
            try:
                pl_len = len(rtp.legacy_payload)
                # Older streaming model has different payload boundary: pkt end.
                payload = rtp.legacy_payload
                pl_len_crypted = pl_len & ~0xf
                pl_len_clear = pl_len & 0xf
                if(pl_len_crypted % 16 == 0):
                    # Decrypt using RSA key
                    c  = AES.new(key=self.session_key, mode=AES.MODE_CBC, iv=self.session_iv)
                    # decrypt the encrypted portion:
                    data = c.decrypt(payload[0:pl_len_crypted])
                    # append the unencrypted trailing bytes (fewer than 16)
                    data += payload[pl_len_crypted:pl_len]
                # else:
                #     data = payload[0:pl_len]
            except (KeyError, ValueError) as e:
                self.audio_screen_logger.error(f'RTP AES MODE_CBC decrypt: {repr(e)}')
        else:
            try:
                c = ChaCha20_Poly1305.new(key=self.session_key, nonce=rtp.nonce)
                c.update(rtp.aad)  # necessary at least for RTP type 103.
                data = c.decrypt_and_verify(rtp.payload, rtp.tag)
            except ValueError as e:
                self.audio_screen_logger.error(f'RTP ChaCha20_Poly1305 decrypt: {repr(e)}')
                pass  # noqa
        return data

    def log(self, rtp):
        if self.isDebug:
            msg = f"v={rtp.version} p={rtp.padding} x={rtp.extension}"
            msg += f" cc={rtp.csrc_count} m={rtp.marker} pt={rtp.payload_type}"
            msg += f" seq={rtp.sequence_no} ts={rtp.timestamp} ssrc={rtp.ssrc}"
            self.audio_file_logger.debug(msg)

    @staticmethod
    def pcm_bytes(frame):
        """Return only valid, interleaved PCM, not FFmpeg alignment padding."""
        if frame.format.name not in ('s16','s32'):
            raise ValueError(f'Unexpected PCM format: {frame.format.name}')
        size = frame.samples * len(frame.layout.channels) * frame.format.bytes
        return bytes(frame.planes[0])[:size]

    def process(self, rtp):
        data = self.decrypt(rtp)
        if isinstance(rtp, RTP_REALTIME) and rtp.hasredundancy:
            # rtp.payloads tuple: type, ts_offset (samples ago), length
            # Set data to start at last block (add all lengths), skip redundancy for now.
            data = data[reduce(add, [row[-1] for row in rtp.block_list]):]
        packet = self.packet_type(data)
        if(len(data) > 0):
            try:
                # FFmpeg may align buffers with padding; only write valid PCM samples.
                chunks = []
                for frame in self.codecContext.decode(packet):
                    if not self.audio_reported:
                        codec = self.codecContext.name.upper()
                        if codec.startswith("PCM"):
                            codec = "PCM"
                        elif codec == "AAC":
                            profile = self.codecContext.profile
                            if profile:
                                codec += " " + str(profile)
                        bits = self.sample_size if codec in ("PCM", "ALAC") else 0
                        self.received = f"{codec}\t{frame.sample_rate}\t{len(frame.layout.channels)}\t{bits}"
                    for output in self.resampler.resample(frame):
                        chunks.append(self.pcm_bytes(output))
                return b''.join(chunks)
            except ValueError as e:
                self.audio_screen_logger.error(repr(e))
                pass  # noqa

    def run(self, rcvr_cmd_pipe, control_conns):
        # Construct locks in the worker, after Windows multiprocessing spawn.
        self.rtp_buffer = (RTPRealtimeBuffer(self.sample_rate, self.spf)
                           if isinstance(self, AudioRealtime) else BufferedPackets(self.buffer_size))
        diagnostics = logging.getLogger("OpenAirPlay.output")
        diagnostics.propagate = False
        diagnostics.setLevel(logging.INFO)
        diagnostics.addHandler(logging.FileHandler("playback.log", encoding="utf-8", mode="w"))
        diagnostics.info("Starting audio worker")
        def report_error(args):
            diagnostics.error("Audio worker error", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
            if os.environ.get("OPENAIRPLAY_PLAYBACK_NOTICE") and args.thread in (server_thread, player_thread):
                os._exit(2)  # Only this failed audio worker. The parent restores availability.
        threading.excepthook = report_error
        # This pipe is between player (read data) and server (write data)
        here, there = multiprocessing.Pipe()
        if control_conns:
            control_recv, control_send = control_conns
        else:
            control_recv, control_send = None, None

        server_thread = threading.Thread(target=self.serve, args=(there, control_recv, control_send))
        player_thread = threading.Thread(target=self.play, args=(rcvr_cmd_pipe, here))

        server_thread.start()
        player_thread.start()

    def msec_to_playout(self, rtp_ts):
        """
        msec until intended playout of RTP packet with timestamp rtp_ts
        """
        if not self.anchorRTPTimestamp:
            return 0
        rtp_ts_diff = ((rtp_ts - self.anchorRTPTimestamp + 0x80000000) & 0xffffffff) - 0x80000000
        millis_to_anchor = int((time.monotonic_ns() - self.anchorMonotonicNanosLocal) * 1e-6)
        return int(1000 * rtp_ts_diff / self.sample_rate) - millis_to_anchor

    def msec_to_playout_with_outdev_delay(self, rtp_ts):
        return int(self.msec_to_playout(rtp_ts) - ((self.sample_delay * 1e3)))

    def samples_elapsed_since_anchor(self):
        realtime_offset_sec = (time.monotonic_ns() - self.anchorMonotonicNanosLocal) * 1e-9
        samples_to_playhead = self.anchorRTPTimestamp + realtime_offset_sec * self.sample_rate
        return samples_to_playhead

    @classmethod
    def spawn(
            cls,
            addr,
            session_key, iv=None,
            audio_format=0, buff_size=None,
            spf=1024,
            streamtype=0,
            control_conns=None,
            isDebug=False,
            aud_params: AudioSetup = None,
    ):
        audio = cls(
            addr,
            session_key, iv,
            audio_format, buff_size,
            spf,
            streamtype,
            control_conns,
            isDebug,
            aud_params,
        )
        # This pipe is reachable from receiver
        rcvr_cmd_pipe, audio.command_chan = multiprocessing.Pipe()
        audio_proc = multiprocessing.Process(target=audio.run, args=(rcvr_cmd_pipe, control_conns))
        audio_proc.start()

        return audio_proc, audio.command_chan


class AudioRealtime(Audio):
    """
    Realtime needs at least a few packets in the buffer to handle jitter.
    """
    def __init__(
            self,
            addr,
            session_key, iv,
            audio_format, buff_size,
            spf,
            streamtype,
            control_conns=None,
            isDebug=False,
            aud_params: AudioSetup = None
    ):
        super(AudioRealtime, self).__init__(
            addr,
            session_key, iv,
            audio_format, buff_size,
            spf,
            streamtype,
            control_conns,
            isDebug,
            aud_params
        )
        self.isDebug = isDebug
        self.socket = get_free_socket() if not addr else addr
        self.port = self.socket.getsockname()[1]
        self.buffer_size = buff_size
        self.anchorRTPTimestamp = None

    def fini_audio_sink(self):
        if self.spectrum is not None:
            self.spectrum.stopped.set()
            self.spectrum.join(timeout=0.2)
        self.sink.close()
        self.pa.terminate()

    def serve(self, serverconn, control_recv, control_send):
        # Always drain UDP independently of the blocking audio device.
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024 * 1024)
        while True:
            data, _ = self.socket.recvfrom(65535)
            if len(data) < 12:
                continue
            pkt = RTP_REALTIME(data)
            self.log(pkt)
            gap = self.rtp_buffer.append(pkt)
            while control_recv and control_recv.poll():
                rtsp = control_recv.recv()
                stamps = rtsp.getRtpTimesAtSender() if rtsp else None
                if stamps:
                    self.rtp_buffer.synchronize(*stamps, rtsp.received_at)
            if gap and control_send:
                control_send.send(f'resend_{gap[0]}/{gap[1]}/0')

    def play(self, rtspconn, serverconn):
        self.init_audio_sink()
        self.rtp_buffer.output_delay = self.sink.get_output_latency()
        log = logging.getLogger("OpenAirPlay.output")
        log.info("Realtime prebuffer 500 ms (%d packets)", self.rtp_buffer.target)
        clock = PlaybackClock(self.sample_rate)
        tempo = Tempo(self.sample_rate, self.channel_count, self.sample_width)
        failures = 0
        try:
            notice = os.environ.get("OPENAIRPLAY_PLAYBACK_NOTICE")
            if notice:
                feed = SpectrumFeed(notice, self.sample_rate, self.channel_count, self.sample_width)
                try:
                    feed.start()
                    self.spectrum = feed
                except RuntimeError:
                    log.warning("Spectrum unavailable")
            while True:
                while rtspconn.poll():
                    message = rtspconn.recv()
                    if message.startswith("flush_seq_rtptime"):
                        seq, stamp = map(int, message.split("-")[-2:])
                        self.rtp_buffer.flush(seq)
                        clock.reset()
                        tempo = Tempo(self.sample_rate, self.channel_count, self.sample_width)
                        self.codecContext.flush_buffers()
                        self.reset_fade()
                        log.info("FLUSH %d", seq)
                item = self.rtp_buffer.take()
                if item is None:
                    continue
                packet, restart = item
                if restart:
                    self.reset_fade()
                    clock.reset()
                audio = self.process(packet) if packet is not None else None
                if audio:
                    speed, jump = clock.update(self.rtp_buffer.sync, packet.timestamp,
                                               self.rtp_buffer.output_delay + tempo.delay)
                    if jump and self.rtp_buffer.realign(jump, self.spf):
                        self.write_pcm(self.fade_out(tempo.finish() + audio))
                        self.reset_fade()
                        continue
                    pcm = tempo.render(audio, speed)
                    if not self.rtp_buffer.playing:
                        pcm += tempo.finish()
                    if pcm:
                        self.write_pcm(pcm)
                else:
                    failures += 1
                    if failures == 1 or failures % 100 == 0:
                        log.warning("Missing or undecodable packets: %d", failures)
                    self.write_pcm(tempo.finish() + bytes(self.spf * self.channel_count * self.sample_width))
                    self.reset_fade()
        finally:
            self.socket.close()
            self.fini_audio_sink()


class AudioBuffered(Audio):
    def __init__(
            self,
            addr,
            session_key, iv=None,
            audio_format=None, buff_size=None,
            spf=1024,
            streamtype=0,
            control_conns=None,
            isDebug=False,
            aud_params: AudioSetup = None
    ):
        super(AudioBuffered, self).__init__(
            addr,
            session_key, iv,
            audio_format, buff_size,
            spf,
            streamtype,
            control_conns,
            isDebug,
            aud_params,
        )
        self.isDebug = isDebug

        self.socket = get_free_socket(addr, tcp=True) if not addr else addr
        self.port = self.socket.getsockname()[1]
        self.control_conns = control_conns

        self.anchorMonotonicNanosLocal = None  # local play start time in nanos
        self.buffer_size = buff_size
        # RTP timestamp of where the play start anchor is
        self.anchorRTPTimestamp = None

    # player plays
    def play(self, rtspconn, serverconn):
        playing = False
        buffer_ready = False
        p_write_avg = deque(maxlen=20)
        p_write = p_write_a = None
        pkt_time_one = ((self.spf / self.sample_rate) * 1e3)
        synced = True

        i = 0
        while True:
            if not playing:
                rtsp_cmd_receiver_timeout = None
            else:
                rtsp_cmd_receiver_timeout = 0
            if not synced:
                rtp_server_wait_timeout = None
            else:
                rtp_server_wait_timeout = 0

            if not self.rtp_buffer.is_empty():
                buffer_ready = True

            try:
                message = serverconn.recv() if serverconn.poll(rtp_server_wait_timeout) else None
            except (EOFError, BrokenPipeError, ConnectionResetError):
                return
            if message is not None:

                if message == "buffer_ready":
                    buffer_ready = True
                elif message == "synced_response":
                    self.audio_screen_logger.info("playback: align playhead response received")
                    ts = self.samples_elapsed_since_anchor()
                    self.audio_screen_logger.info(f"playback: forwarding to timestamp {ts}")
                    self.rtp_buffer.flush(ts, ts=True)
                    synced = True

            if rtspconn.poll(rtsp_cmd_receiver_timeout):
                try:
                    message = rtspconn.recv()
                    if isinstance(message, str):
                        if str.startswith(message, "play"):
                            self.anchorMonotonicNanosLocal = time.monotonic_ns()
                            self.anchorRTPTimestamp = int(str.split(message, "-")[1])
                            if not playing:
                                self.reset_fade()
                            playing = True

                        elif message == "pause":
                            playing = False
                            buffer_ready = False

                        elif str.startswith(message, "flush_from_until_seq"):
                            flush_from, flush_to = map(int, str.split(message, "-")[-2:])
                            serverconn.send(message)
                            playing = False

                except (OSError, EOFError, BrokenPipeError) as e:
                    pass
                except (IndexError, ValueError):
                    pass  # unrecognized message passed

            if playing and (not buffer_ready or self.rtp_buffer.is_empty()):
                time.sleep(0.003)
                continue
            if playing and buffer_ready:
                rtp = self.rtp_buffer.pop()
                if rtp:
                    if p_write_a:
                        msec_to_playout = self.msec_to_playout(rtp.timestamp) - p_write_a
                        if i % 1000 == 0:
                            self.audio_screen_logger.info(f"playback: offset is {msec_to_playout:+3.2} msec")

                        if i % 20 == 0:
                            print(f'playout offset: {msec_to_playout:+3.2} msec (relative to self)     ', end='\r', flush=False)

                        if msec_to_playout > 0:
                            time.sleep((msec_to_playout) * 10**-3)
                            msec_to_playout = self.msec_to_playout(rtp.timestamp) - p_write_a

                        if msec_to_playout < -pkt_time_one:
                            self.rtp_buffer.pop()
                            msec_to_playout = self.msec_to_playout(rtp.timestamp) - p_write_a

                    pre_proc = time.monotonic_ns()
                    audio = self.process(rtp)

                    if audio:
                        self.write_pcm(audio)
                        post_proc = time.monotonic_ns()
                        p_write = post_proc - pre_proc
                        p_write_avg.append(p_write * 1e-6)
                        p_write_a = sum(p_write_avg) / len(p_write_avg)

                        i += 1

    # server fills the buffer, and admits packets within desired timestamp ranges.
    def serve(self, playerconn, control_recv, control_send):
        self.init_audio_sink()

        conn, addr = self.socket.accept()
        flush_until = None
        need_newer_data = False
        try:
            while True:
                try:
                    while playerconn.poll():
                        message = playerconn.recv()
                        if str.startswith(message, "flush_from_until_seq"):
                            self.audio_screen_logger.info(f"server: player requested flush: {message}")
                            flush_from, flush_until = map(int, str.split(message, "-")[-2:])
                            self.rtp_buffer.flush(flush_until)
                        elif message == "on_time_data_request":
                            self.audio_screen_logger.debug("server: ontime data request received")
                            need_newer_data = True
                except EOFError as e:
                    self.audio_screen_logger.error(repr(e))

                # Receive RTP packets from the TCP stream:
                message = conn.recv(2, socket.MSG_WAITALL)
                if len(message) != 2:
                    break
                if message:
                    # Each RTP packet is preceeded by a uint16 of its size
                    data_len = int.from_bytes(message, byteorder='big')
                    # Then the RTP packet:
                    data = conn.recv(data_len - 2, socket.MSG_WAITALL)

                    if len(data) != data_len - 2 or len(data) < 12:
                        break
                    rtp = RTP_BUFFERED(data)
                    self.log(rtp)
                    msec_to_playout = self.msec_to_playout_with_outdev_delay(rtp.timestamp)
                    if flush_until is None:
                        self.rtp_buffer.append(rtp)
                    else:

                        msg = f"server: searching sequence {flush_until} -"
                        msg += f" current is {rtp.sequence_no}"
                        self.audio_screen_logger.debug(msg)
                        # only admit data newer than our jump target
                        if (rtp.sequence_no - flush_until) % (1 << 24) < (1 << 23):
                            if flush_from == 0:
                                self.audio_screen_logger.debug("server: buffer init")
                                self.rtp_buffer.clear()
                            self.rtp_buffer.append(rtp)
                            flush_until = None
                            playerconn.send("buffer_ready")
                    if need_newer_data:
                        if abs(msec_to_playout) >= 1e2:
                            need_newer_data = False
                            playerconn.send("synced_response")

        except KeyboardInterrupt:
            pass
        finally:
            # Give the player time to drain queued audio before closing the pipe.
            deadline = time.monotonic() + 5
            while not self.rtp_buffer.is_empty() and time.monotonic() < deadline:
                time.sleep(0.02)
            conn.close()
            self.socket.close()
