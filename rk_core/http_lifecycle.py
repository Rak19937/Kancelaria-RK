"""Drain accepted HTTP connections before allowing backup/sync/lease release.
A timed-out drain is a failure, never permission to synchronize live data.
"""
from http.server import ThreadingHTTPServer
import socket
import threading
import time

class DrainableHTTPServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    max_connections=16
    drain_timeout=30.0
    socket_timeout=15.0
    def __init__(self,*args,**kwargs):
        self.draining=threading.Event()
        self._active=set();self._condition=threading.Condition()
        self.drain_confirmed=False
        super().__init__(*args,**kwargs)
    def get_request(self):
        request,address=super().get_request()
        request.settimeout(self.socket_timeout)
        return request,address
    def process_request(self,request,client_address):
        with self._condition:
            reject=self.draining.is_set() or len(self._active)>=self.max_connections
            if not reject:self._active.add(request)
        if reject:
            self.shutdown_request(request);return
        try:super().process_request(request,client_address)
        except BaseException:
            with self._condition:
                self._active.discard(request);self._condition.notify_all()
            raise
    def process_request_thread(self,request,client_address):
        try:super().process_request_thread(request,client_address)
        finally:
            with self._condition:
                self._active.discard(request);self._condition.notify_all()
    def shutdown(self):
        self.draining.set()
        return super().shutdown()
    def server_close(self):
        self.draining.set()
        super().server_close()
        deadline=time.monotonic()+self.drain_timeout
        with self._condition:
            while self._active:
                left=deadline-time.monotonic()
                if left<=0:break
                self._condition.wait(left)
            if not self._active:
                self.drain_confirmed=True;return
            sockets=tuple(self._active)
        # Wake blocked network I/O; still wait for every handler's finally.
        for conn in sockets:
            try:conn.shutdown(socket.SHUT_RDWR)
            except OSError:continue
        deadline=time.monotonic()+5
        with self._condition:
            while self._active:
                left=deadline-time.monotonic()
                if left<=0:raise RuntimeError('Nie wygaszono wszystkich żądań HTTP; nie wolno synchronizować ani zwalniać blokady danych.')
                self._condition.wait(left)
            self.drain_confirmed=True
