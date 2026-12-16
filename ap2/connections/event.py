import socket
import multiprocessing
import os

from ..utils import get_file_logger


class EventGeneric:
    def __init__(self, addr=None, port=None, name='events', shared_key=None, isDebug=False):
        self.name = name
        self.isDebug = isDebug
        self.shared_key = shared_key
        self.port = port or 0
        if addr is not None:
            self.addr, _ = addr
        else:
            self.addr  = "0.0.0.0"
        self.file = f"./{self.name}.bin"

    def serve(self, listener):
        with listener:
            conn, addr = listener.accept()
            with conn:
                if self.isDebug:
                    logger = get_file_logger(self.name, level="DEBUG")
                    logger.debug(f"Open connection from {addr[0]}:{addr[1]}")
                try:
                    if self.isDebug:
                        with open(self.file, "wb") as trace:
                            while data := conn.recv(4096):
                                trace.write(data)
                    else:
                        while conn.recv(4096):
                            pass
                except (ConnectionError, KeyboardInterrupt):
                    pass
                finally:
                    if self.isDebug and os.path.exists(self.file):
                        os.remove(self.file)

    @staticmethod
    def spawn(addr=None, port=None, name='events', shared_key=None, isDebug=False):
        event = EventGeneric(addr, port, name, shared_key, isDebug)
        # Listen before replying to SETUP. Windows can take time to start a worker.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind((event.addr, event.port))
            listener.listen(1)
            port = listener.getsockname()[1]
            worker = multiprocessing.Process(target=event.serve, args=(listener,))
            worker.start()
        return port, worker
