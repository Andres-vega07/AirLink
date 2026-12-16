from types import SimpleNamespace
from array import array
import re, socket, unittest
from ap2.airplay1 import AP1Security
from ap2.connections.audio import Audio, BufferedPackets, RTPRealtimeBuffer

def packet(seq):
    return SimpleNamespace(sequence_no=seq,timestamp=seq*352)

class TestPlayback(unittest.TestCase):
    def test_sync_start(self):
        q=RTPRealtimeBuffer(44100,352)
        q.output_delay=0.08
        q.synchronize((1000-88200)&0xffffffff,1000,10)
        self.assertAlmostEqual(q.deadline(1000,10.5),11.92)
        self.assertIsNone(q.deadline(1000,15))
        q.start_deadline=11.92
        q.flush(20)
        self.assertIsNone(q.start_deadline)

    def test_realtime(self):
        q=RTPRealtimeBuffer(44100,352)
        self.assertEqual(q.target,63)
        for seq in range(100,108):
            q.append(packet(seq))
        q.flush(104)
        for seq in range(108,166):
            q.append(packet(seq))
        q.append(packet(102))
        self.assertIsNone(q.take())
        q.append(packet(166))
        self.assertEqual([q.take()[0].sequence_no for _ in range(63)],list(range(104,167)))
        q.flush(167)
        self.assertIsNone(q.take())

    def test_reorder_wrap_duplicate_and_loss(self):
        q=RTPRealtimeBuffer(48000,480)
        self.assertEqual(q.target,50)
        q.flush(65534)
        for n in [0,65535,65534,65535,1]+list(range(3,50)):
            q.append(packet(n))
        self.assertEqual([q.take()[0].sequence_no for _ in range(4)],[65534,65535,0,1])
        self.assertIsNone(q.take()[0])
        self.assertEqual(q.take()[0].sequence_no,3)

    def test_buffered(self):
        q=BufferedPackets(100)
        for i in range(100,108):
            q.append(packet(i))
        q.flush(104)
        self.assertEqual([q.pop().sequence_no for _ in range(4)],[104,105,106,107])
        q.flush(0)
        for i in [16777214,16777215,0,1]:
            q.append(packet(i))
        q.flush(0)
        self.assertEqual(q.pop().sequence_no,0)

    def test_ramp(self):
        a=Audio.__new__(Audio)
        a.sample_rate=44100
        a.channel_count=2
        a.reset_fade()
        self.assertEqual(a.fade_in(bytes(1024)),bytes(1024))
        block=array('h',[12000,-12000]*352).tobytes()
        out=array('h',a.fade_in(block)+a.fade_in(block))
        self.assertEqual(out[0],0)
        self.assertEqual(out[-2],12000)
        self.assertEqual(out[::2].tolist(),sorted(out[::2]))
        self.assertTrue(all(l==-r for l,r in zip(out[::2],out[1::2])))
        self.assertEqual(a.fade_in(block),block)

    def test_classic_reference(self):
        expected=re.search('must produce "([^"]+)',AP1Security.__doc__)[1]
        self.assertEqual(AP1Security.compute_apple_response('OL/y7hDI1kMrsW8Q7oim4Q',socket.inet_aton('192.168.128.224'),bytes.fromhex('485d607cee22')),expected)

if __name__=='__main__':
    unittest.main()
