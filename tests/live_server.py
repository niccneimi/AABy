import socket
import threading
import time
from contextlib import contextmanager

import uvicorn


@contextmanager
def serve(app, port=0):
    sock = socket.socket()
    sock.bind(('127.0.0.1', port))
    actual_port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    try:
        while not server.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                raise RuntimeError('Test server did not start')
            time.sleep(0.02)
        yield f'http://127.0.0.1:{actual_port}'
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
