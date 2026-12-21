"""VoiceLab publishes only visible track metadata to this loopback endpoint."""
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALLOW = {'http://127.0.0.1:8784', 'http://localhost:8784'}
OPS = {'next', 'prev', 'play', 'pause', 'compare', 'pauses', 'undo', 'favorite'}


class Lab:
    def __init__(self):
        self.cv = threading.Condition()
        self.latest = {}
        self.ts = 0
        self.pending = self.receipt = None
        self.server = None

    def snapshot(self):
        with self.cv:
            return self.latest.copy() if time.monotonic()-self.ts < 1.65 else {}

    def poll(self, body):
        with self.cv:
            if not isinstance(body.get('tab'),str):
                return {}
            ack = body.pop('ack',None)
            if self.pending and self.pending['tab'] == body['tab'] and isinstance(ack,dict):
                if ack.get('id') == self.pending['id']:
                    self.receipt = ack
                    self.cv.notify_all()
                    self.pending = None
            if body.get('focused') and isinstance(body.get('selected'),dict):
                self.latest, self.ts = body, time.monotonic()
                if self.pending and self.pending['tab'] == body['tab'] and not self.pending['sent']:
                    self.pending['sent'] = True
                    return self.pending.copy()
            elif self.latest.get('tab') == body['tab']:
                self.latest = {}
            return {}

    def command(self, snap, op, **values):
        if op not in OPS or not snap:
            return None
        with self.cv:
            if self.snapshot().get('tab') != snap.get('tab') or self.pending:
                return None
            self.receipt = None
            self.pending = dict(op=op,tab=snap['tab'],id=secrets.token_hex(8),sent=False,
                                selected=snap['selected']['key'],**values)
            self.cv.wait_for(lambda:self.receipt is not None, timeout=1.8)
            self.pending = None
            return self.receipt

    def start(self):
        lab = self

        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def allowed(self):
                return self.path == '/lab' and self.headers.get('Origin') in ALLOW and \
                    self.headers.get('Host') == '127.0.0.1:8786'

            def reply(self, body):
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header('Content-Type','application/json')
                self.send_header('Cache-Control','no-store')
                self.send_header('Access-Control-Allow-Origin',self.headers['Origin'])
                self.send_header('Access-Control-Allow-Headers','Content-Type')
                self.send_header('Access-Control-Allow-Methods','POST, OPTIONS')
                self.send_header('Access-Control-Max-Age','600')
                self.send_header('Content-Length',str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_OPTIONS(self):
                if self.allowed():
                    return self.reply({})
                self.send_error(403)

            def do_POST(self):
                if not self.allowed() or self.headers.get_content_type() != 'application/json':
                    return self.send_error(403)
                try:
                    self.connection.settimeout(2)
                    size = int(self.headers['Content-Length'])
                    if not 0 < size < 32768:
                        raise ValueError
                    content = json.loads(self.rfile.read(size))
                    if not isinstance(content,dict):
                        raise ValueError
                    self.reply(lab.poll(content))
                except (ValueError,TypeError):
                    self.send_error(400)
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(('127.0.0.1',8786), Endpoint)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
