import logging, math, unittest
from array import array
from types import SimpleNamespace
from ap2.connections.playback_clock import PlaybackClock, Tempo
from ap2.connections.audio import RTPRealtimeBuffer, Audio

class SyncTests(unittest.TestCase):
    def test_bands(self):
        for err in (0, 0.015, -0.015, 0.05, -0.05, 0.2, -0.2):
            c=PlaybackClock(48000)
            prev=1
            for i in range(15):
                now=10+i/4
                speed,jump=c.update((0,now,84000),round((err+0.1)*48000)&0xffffffff,0.1,now)
                self.assertLessEqual(abs(speed-prev),0.002501)
                self.assertEqual(jump,0)
                prev=speed
            self.assertAlmostEqual(speed,1 if abs(err)<0.020 else 1-err*0.1)
            self.assertEqual(c.update((0,10,84000),0,0,20),(1,0))

    def test_confirmed_and_transient(self):
        for sign in [-1,1]:
            c=PlaybackClock(44100)
            t=round(sign*0.4*44100)&0xffffffff
            self.assertEqual(c.update((0,10,77175),t,0,10)[1],0)
            self.assertEqual(c.update((0,10,77175),t+11025,0,10.25)[1],0)
            self.assertAlmostEqual(c.update((0,10.5,77175),t,0,10.5)[1],sign*0.4)
            q=RTPRealtimeBuffer(44100,352)
            for seq in range(200):
                q.append(SimpleNamespace(sequence_no=seq,timestamp=352*seq))
            q.take()
            self.assertTrue(q.realign(sign*0.4,352))
            self.assertFalse(q.playing)
            self.assertEqual(q.next_seq,51 if sign<0 else 1)
            self.assertGreaterEqual(len(q.pending),q.target)

    def test_pcm(self):
        a=Audio.__new__(Audio)
        a.sample_rate=44100
        a.channel_count=2
        a.reset_fade()
        pcm=array('h',[12000,-12000]*352).tobytes()
        self.assertEqual(Tempo(44100,2).render(pcm,1.0),pcm)
        self.assertEqual(a.fade_out(pcm)[-4:],bytes(4))

    def test_tracking(self):
        logging.getLogger('OpenAirPlay.output').setLevel(logging.WARNING)
        for rate,offset in [(44100,0.06),(44100,-0.06),(48000,0.18),(48000,-0.18)]:
            c=PlaybackClock(rate)
            tempo=Tempo(rate,2)
            count=0
            block=array('h',[int(10000*math.sin(2*math.pi*i/44)) for i in range(352) for _ in range(2)]).tobytes()
            for sample in range(0,35*rate,352):
                now=10+count/rate
                ref=(count-round(offset*rate))&0xffffffff
                speed,jump=c.update((ref,now,int(rate*1.75)),sample,tempo.delay,now)
                self.assertFalse(jump)
                pcm=tempo.render(block,speed)
                count+=len(pcm)//4
            count+=len(tempo.finish())//4
            final=offset+(sample+352-count)/rate
            print('Hz',rate,'Initial ms',round(offset*1000),'Final ms',round(final*1000,1))
            self.assertLess(abs(final),0.021)
if __name__=='__main__':unittest.main()
