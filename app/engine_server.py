"""Unix socket transport. Deploy with network_mode:none and only the PDF volume."""

import json
import os
import socketserver
import subprocess
from pathlib import Path
from threading import BoundedSemaphore

from .capacity import worker_slots
from .office import office_template

SOCKET = os.getenv("ENGINE_SOCKET", "/ipc/engine.sock")


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        raw = self.rfile.readline(100000)
        try:
            payload = json.loads(raw)
            from .supervise import execute_bounded

            reply = execute_bounded(payload)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            reply = {"error": "The document engine could not finish this job."}
        self.wfile.write(json.dumps(reply).encode() + b"\n")


class EngineServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    def __init__(self, *args):
        self.slots = BoundedSemaphore(worker_slots())
        super().__init__(*args)

    def process_request(self, request, client_address):
        self.slots.acquire()
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


if __name__ == "__main__":
    os.umask(0o077)
    path = Path(SOCKET)
    if path.is_socket():
        path.unlink()
    os.environ["MRH_ENGINE_SERVER"] = "1"
    with office_template(), EngineServer(SOCKET, Handler) as server:
        server.serve_forever()
