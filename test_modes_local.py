import os, tempfile, time, socket, sys
from pathlib import Path

os.environ['LOCALAPPDATA']=tempfile.mkdtemp()
from receiver_ui import *
from zeroconf import Zeroconf, IPVersion
app=QApplication([])
real_popen = subprocess.Popen
def isolated_engine(command, **kwargs):
    return real_popen([*command, '--port', '17001'], **kwargs)
subprocess.Popen = isolated_engine
w=ReceiverWindow()
w.name = "TestModes" + uuid.uuid4().hex[:6]
w.panel.setProperty("receiverName", w.name)
w.output_line.connect(lambda line:print(line.decode(errors="ignore").strip()))
w.ensurePolished()
route=netifaces.gateways()['default'][2][1]
ip=netifaces.ifaddresses(route)[2][0]['addr']
mac=netifaces.ifaddresses(route)[netifaces.AF_LINK][0]['addr'].replace(':','').upper()
z=Zeroconf(ip_version=IPVersion.V4Only)
def wait(predicate):
    end=time.time()+13
    while time.time()<end:
        app.processEvents()
        if predicate():return
        time.sleep(.05)
    raise RuntimeError(w.panel.property("hint"))
try:
    from PySide6.QtWidgets import QComboBox
    assert not w.findChildren(QComboBox)
    wait(lambda: w.panel.property("statusKey")=="available")
    typ='_airplay._tcp.local.'
    info=z.get_service_info(typ,w.name+'.'+typ,timeout=3000)
    assert info and info.port==17001
    props=info.properties
    assert props[b'cn']==b'0,1'
    assert props[b'features']==b'0x404fc200,0x1c200'
    print("PASS stable capabilities and exact name",w.name)
    import http.client,plistlib
    conn=socket.create_connection((ip,info.port),4)
    with conn, conn.makefile('rb') as file:
        conn.sendall(b'GET /info RTSP/1.0\r\nCSeq: 1\r\n\r\n')
        assert b'200' in file.readline()
        size=int(http.client.parse_headers(file)['Content-Length'])
        details=plistlib.loads(file.read(size))
        assert details['name']==w.name
        formats=details['supportedFormats']
        assert formats['bufferStream']==0
        assert formats['audioStream'] & (1<<21) and formats['audioStream'] & (1<<18)
        print('PASS realtime format announcement',formats)
    w.read_status('PCM_OUTPUT_ACTIVE\tAltavoces (Synido LiveMix)\tALAC\t44100\t2\t16\t44100\t16\t2'.encode())
    assert '44'+TEXT['decimal']+'1 kHz' in w.panel.property("inputText") and 'PCM' in w.panel.property("outputText")
    w.panel.setProperty("receiverName", w.default_name)
    w.panel.setProperty("receiverName", w.name)
    w.read_status(b'AIRPLAY_SESSION_ENDED')
    assert w.panel.property("outputText")==w.panel.property("inputText")
    for trigger in ('network','resume','worker'):
        old=w.process.pid
        if trigger=='network':
            w.network=('changed',)
            w.check_health()
        if trigger=='resume':
            w.last_check-=30
            w.check_health()
        if trigger=='worker':
            w.read_status(b'SESSION AUDIO_FAILED')
        wait(lambda:w.process and w.process.pid!=old and w.listening and not w.stopping)
        print('PASS recovery', trigger)
finally:
    z.close()
    w.close()
    wait(lambda: w.process is None)




