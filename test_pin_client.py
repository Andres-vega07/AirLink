import asyncio, os, plistlib, socket, sys
from pyatv.auth.hap_pairing import TRANSIENT_CREDENTIALS
from pyatv.protocols.airplay.auth import hap_transient,verify_connection
from pyatv.support.http import http_connect
async def test():
    ip=sys.argv[1]
    with socket.create_connection((ip,17001),4) as s:
        s.sendall(b'SETUP rtsp://local/1 RTSP/1.0\r\nCSeq: 1\r\nContent-Length: 0\r\n\r\n')
        assert b'403' in s.recv(1024)
    hap_transient.TRANSIENT_PIN=int(os.environ.pop('TEST_LOCAL_CODE'))
    http=await http_connect(ip,17001)
    try:
        await verify_connection(TRANSIENT_CREDENTIALS,http)
        reply=await http.get('/info')
        assert reply.code==200
        info=plistlib.loads(reply.body)
        assert info['supportedFormats']['bufferStream'] == (1<<21)
        assert info['features'] & (1<<40) and not info['features'] & (1<<20)
        print('PASS pin and encrypted format announcement')
    finally:
        http.close()
asyncio.run(asyncio.wait_for(test(),12))
