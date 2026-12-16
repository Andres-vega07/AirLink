import av,struct
from ap2.connections.audio import Audio,AudioSetup
from ap2.connections.playback_clock import Tempo
ctx=av.CodecContext.create('alac','w')
ctx.sample_rate=48000
ctx.layout='stereo'
ctx.format='s32p'
ctx.open()
frame=av.AudioFrame(format='s32p',layout='stereo',samples=4096)
frame.sample_rate=48000
samples=[((i*8191)%16777216)-8388608 for i in range(4096)]
for plane in frame.planes:plane.update(struct.pack('<4096i',*(i<<8 for i in samples)))
packet=ctx.encode(frame)[0]
dec=av.CodecContext.create('alac','r')
dec.extradata=AudioSetup(codec_tag='alac',sr=48000,ss=24,cc=2,spf=4096).get_extra_data()
decoded=dec.decode(packet)[0]
assert decoded.sample_rate==48000
resampler=av.AudioResampler(format='s32',layout='stereo',rate=48000)
pcm=Audio.pcm_bytes(resampler.resample(decoded)[0])
assert Audio.pack_pcm(pcm,4,24)==b''.join(i.to_bytes(3,'little',signed=True)*2 for i in samples)
assert Audio.pack_pcm(pcm,4,16)==b''.join((i>>8).to_bytes(2,'little',signed=True)*2 for i in samples)
assert Tempo(48000,2,4).render(pcm,1)==pcm
print('PASS 4096 stereo samples 24 bit exact, 16 bit fallback')
