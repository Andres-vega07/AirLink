import av, os, time, tempfile, socket, subprocess, threading, sys, re, struct, base64, pathlib, netifaces, plistlib, math
from ap2.playfair import AIRPORT_PRIVATE_KEY, RSA, PKCS1_OAEP
from ap2.connections.spectrum import open_meter, read_meter
from Crypto.Cipher import AES,ChaCha20_Poly1305
route=netifaces.gateways()['default'][2][1]
ip=netifaces.ifaddresses(route)[2][0]['addr']
ctx=av.CodecContext.create('alac','w')
ctx.sample_rate=44100
ctx.layout='stereo'
ctx.format='s16p'
frame=av.AudioFrame(format='s16p',layout='stereo',samples=352)
frame.sample_rate=44100
for plane in frame.planes:plane.update(struct.pack('<352h',*(int(24*math.sin(i*math.pi/44)) for i in range(352))))
payload=bytes((ctx.encode(frame)+ctx.encode(None))[0])
print('ALAC bytes',len(payload))
def run(mode):
    realtime = mode in ('classic','rt48','fallback')
    rate,bits = (48000,24) if mode=='rt48' else (44100,16)
    block = payload
    if bits==24:
        enc24=av.CodecContext.create('alac','w')
        enc24.sample_rate=rate
        enc24.layout='stereo'
        enc24.format='s32p'
        frame24=av.AudioFrame(format='s32p',layout='stereo',samples=352)
        frame24.sample_rate=rate
        for plane in frame24.planes:
            plane.update(struct.pack('<352i',*(int(6001*math.sin(i*math.pi/44))*256 for i in range(352))))
        block=bytes((enc24.encode(frame24)+enc24.encode(None))[0])
        assert enc24.extradata[17]==24
    temp=pathlib.Path(tempfile.mkdtemp())
    marker=temp/f'pcm-{temp.name}'
    proc=subprocess.Popen([sys.executable,'-u','ap2-receiver.py','--managed','--port','17000','-n',route,'-m','AudioTest'+mode],env=dict(os.environ,LOCALAPPDATA=str(temp),OPENAIRPLAY_PLAYBACK_NOTICE=str(marker)),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    ready=threading.Event()
    def watch():
        for b in proc.stdout:
            line=b.decode(errors='replace').strip()
            if 'serving on ' in line:ready.set()
            if not line.startswith('[comtypes'):print(line[:160])
    threading.Thread(target=watch,daemon=True).start()
    meter=None
    try:
        if realtime:
            meter=open_meter(marker,create=True)
            meter.buf[15]=1
            updates=set()
        assert ready.wait(10)
        with socket.create_connection((ip,17000),6) as s,s.makefile('rb') as f,socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp:
            def request(cmd,h='',body=b''):
                s.sendall((f'{cmd} rtsp://{ip}/1 RTSP/1.0\r\nCSeq: 1\r\n{h}Content-Length: {len(body)}\r\n\r\n').encode()+body)
                status=f.readline()
                assert b'200' in status,status
                headers={}
                while True:
                    line=f.readline().decode().strip()
                    if not line:break
                    k,v=line.split(':',1)
                    headers[k]=v.strip()
                return headers,f.read(int(headers.get('Content-Length','0')))
            request('OPTIONS','Apple-Challenge: sGSTMmt+8AB8B+ee/KwdHw\r\n')
            key=os.urandom(16);iv=os.urandom(16)
            if realtime:
                def b64(data):return base64.b64encode(data).decode().rstrip('=')
                enc=PKCS1_OAEP.new(RSA.import_key(AIRPORT_PRIVATE_KEY).publickey()).encrypt(key)
                sdp=f'v=0\r\nm=audio 0 RTP/AVP 96\r\na=rtpmap:96 AppleLossless\r\na=fmtp:96 352 0 {bits} 40 10 14 2 255 0 0 {rate}\r\na=rsaaeskey:{b64(enc)}\r\na=aesiv:{b64(iv)}\r\n'
                request('ANNOUNCE','Content-Type: application/sdp\r\n',sdp.encode())
                udp.bind((ip,0));udp.settimeout(4)
                headers,_=request('SETUP',f'Transport: RTP/AVP/UDP;unicast;mode=record;control_port=6001;timing_port={udp.getsockname()[1]}\r\n')
                port=int(re.search('server_port=([0-9]+)',headers['Transport'])[1])
                control_port=int(re.search('control_port=([0-9]+)',headers['Transport'])[1])
                assert udp.recv(64)[:2]==b'\x80\xd2'
            else:
                def setup(data):
                    return plistlib.loads(request('SETUP','Content-Type: application/x-apple-binary-plist\r\n',plistlib.dumps(data,fmt=plistlib.FMT_BINARY))[1])
                import uuid
                setup(dict(sessionUUID=str(uuid.uuid4()),timingProtocol='PTP'))
                key=os.urandom(32)
                if mode=='hires':
                    port=setup(dict(streams=[dict(type=103,ct=2,spf=4096,shk=key,audioFormat=1<<21,streamConnectionID=123)]))['streams'][0]['dataPort']
                elif mode=='auto':
                    port=setup(dict(streams=[dict(type=103,ct=4,spf=1024,shk=key,audioFormat=1<<22,streamConnectionID=123)]))['streams'][0]['dataPort']
                else:
                    stream=setup(dict(streams=[dict(type=96,ct=2,spf=352,shk=key,audioFormat=1<<18,controlPort=6001)]))['streams'][0]
                    port,control_port=stream['dataPort'],stream['controlPort']
            request('RECORD')
            time.sleep(1)
            if mode=='hires':
                ctx=av.CodecContext.create('alac','w')
                ctx.sample_rate=48000
                ctx.layout='stereo'
                ctx.format='s32p'
                ctx.open()
                assert ctx.extradata[17]==24
                frame=av.AudioFrame(format='s32p',layout='stereo',samples=4096)
                frame.sample_rate=48000
                for plane in frame.planes:
                    plane.update(struct.pack('<4096i',*(int(6000*math.sin(i*math.pi/32))*256 for i in range(4096))))
                with socket.create_connection((ip,port),5) as channel:
                    for seq in range(45):
                        packet=ctx.encode(frame)[0]
                        head=b'\x80'+seq.to_bytes(3,'big')+struct.pack('>II',10000+seq*4096,1)
                        nonce=seq.to_bytes(8,'little')
                        c=ChaCha20_Poly1305.new(key=key,nonce=nonce)
                        c.update(head[4:])
                        data=head+b''.join(c.encrypt_and_digest(bytes(packet)))+nonce
                        channel.sendall(struct.pack('>H',len(data)+2)+data)
                    request('SETRATEANCHORTIME','Content-Type: application/x-apple-binary-plist\r\n',plistlib.dumps(dict(rate=1,rtpTime=10000),fmt=plistlib.FMT_BINARY))
                    time.sleep(1)
                    assert marker.exists() and b'ALAC\t48000\t2\t24\t48000' in marker.read_bytes(),temp
                    print('PASSED',mode,marker.read_bytes())
                    marker.unlink()
                    pathlib.Path(str(marker)+'.switch').touch()
                    time.sleep(1.5)
                    assert marker.exists(), 'device reopen'
                    print('PASSED device reopen',marker.read_bytes())
                return
            if mode=='auto':
                ctx=av.CodecContext.create('aac','w')
                ctx.sample_rate=44100
                ctx.layout='stereo'
                ctx.format='fltp'
                frame=av.AudioFrame(format='fltp',layout='stereo',samples=1024)
                frame.sample_rate=44100
                for plane in frame.planes:
                    plane.update(struct.pack('<1024f',*(0.001*math.sin(i*math.pi/32) for i in range(1024))))
                with socket.create_connection((ip,port),5) as channel:
                    for seq in range(80):
                        for packet in ctx.encode(frame):
                            head=b'\x80'+seq.to_bytes(3,'big')+struct.pack('>II',10000+seq*1024,1)
                            nonce=seq.to_bytes(8,'little')
                            c=ChaCha20_Poly1305.new(key=key,nonce=nonce)
                            c.update(head[4:])
                            data=head+b''.join(c.encrypt_and_digest(bytes(packet)))+nonce
                            channel.sendall(struct.pack('>H',len(data)+2)+data)
                    request('SETRATEANCHORTIME','Content-Type: application/x-apple-binary-plist\r\n',plistlib.dumps(dict(rate=1,rtpTime=11024),fmt=plistlib.FMT_BINARY))
                    time.sleep(2)
                    assert marker.exists() and b'AAC' in marker.read_bytes() and marker.read_bytes().endswith(b'\t0\t44100\t16\t2'),temp
                    print('PASSED',mode,marker.read_bytes())
                return
            start=time.monotonic()
            for seq in range(1,2000 if mode=='lossless' else 470):
                if seq==22:
                    request('FLUSH','RTP-Info: seq=17;rtptime=15984\r\n')
                if seq==30 and realtime:
                    now_rtp=10000+seq*352
                    sync=struct.pack('>BBHIQI',128,212,4,(now_rtp-int(1.2*rate))&0xffffffff,0,now_rtp)
                    started=time.monotonic()
                    udp.sendto(sync,(ip,control_port))
                if mode=='lossless' and seq%125==30:
                    now_rtp=10000+seq*352
                    latency=77175 if seq<400 else 83790
                    sync=struct.pack('>BBHIQI',128,212,4,(now_rtp-latency)&0xffffffff,0,now_rtp)
                    udp.sendto(sync,(ip,control_port))
                head=struct.pack('>BBHII',128,96,seq,10000+seq*352,1)
                if realtime:
                    n=len(block)//16*16
                    data=AES.new(key,AES.MODE_CBC,iv).encrypt(block[:n])+block[n:]
                else:
                    nonce=seq.to_bytes(8,'little')
                    c=ChaCha20_Poly1305.new(key=key,nonce=nonce)
                    c.update(head[4:])
                    data=b''.join(c.encrypt_and_digest(payload))+nonce
                udp.sendto(head+data,(ip,port))
                time.sleep(max(0,start+seq*352/rate-time.monotonic()))
                if meter is not None:
                    stamp=struct.unpack_from('<Q',meter.buf)[0]
                    if stamp:
                        updates.add(stamp)
                if seq<79: assert not marker.exists()
                if seq>=30 and realtime and time.monotonic()-started<0.87:
                    assert not marker.exists(), 'early playback'
            assert marker.exists() and marker.read_bytes().endswith(f'ALAC\t{rate}\t2\t{bits}\t{rate}\t{bits}\t2'.encode()),temp
            print('PASSED',mode,marker.read_bytes())
            if meter is not None:
                assert len(updates)>=2, ('spectrum update count',len(updates))
                assert max(read_meter(meter))<0.1, 'quiet tone must stay near silence'
                print('PASSED spectrum',len(updates),'updates')
            request('TEARDOWN')
    finally:
        if meter is not None:
            meter.close()
            meter.unlink()
        proc.stdin.write(b'stop\n');proc.stdin.flush();proc.wait(12)
        log=temp/'OpenAirPlay'/'playback.log'
        if log.exists():print(log.read_text()[-900:])
        if realtime: assert 'Sync: sender 1200 ms' in log.read_text()
        if mode=='lossless':
            report=log.read_text()
            assert 'Audio worker error' not in report and 'Tracking:' in report
            assert 'tempo 0.9' in report,report
for mode in sys.argv[1:]:run(mode)

