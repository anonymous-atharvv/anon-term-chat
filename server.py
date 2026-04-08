import http.server
import socketserver
import json
import time
import threading
import urllib.parse
from http.server import SimpleHTTPRequestHandler
import os

# ──────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────
PORT = int(os.environ.get('PORT', 8000))
MAX_MESSAGES_PER_ROOM = 500   # Keep last N messages in memory per room
MESSAGE_TTL_SECONDS = 86400   # Discard messages older than 24 hours (so rooms persist overnight)

# ──────────────────────────────────────────────
# Shared state — all guarded by _lock
# ──────────────────────────────────────────────
_lock = threading.Lock()                 # FIX #3: protect shared state across threads
_counter = 0                             # FIX #1: monotonic counter replaces time.time()*1000


def next_id() -> int:
    """Thread-safe, strictly monotonic message ID generator."""
    global _counter
    with _lock:
        _counter += 1
        return _counter


# { room_name: [ {id, timestamp, username, text, type} ] }
CHATS: dict[str, list] = {}


# ──────────────────────────────────────────────
# Request Handler
# ──────────────────────────────────────────────
class ChatRequestHandler(SimpleHTTPRequestHandler):

    # Silence noisy access log in production; set to True for debugging
    LOG_REQUESTS = os.environ.get('LOG_REQUESTS', 'false').lower() == 'true'

    def log_message(self, format, *args):
        if self.LOG_REQUESTS:
            super().log_message(format, *args)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path   = parsed.path
        query  = urllib.parse.parse_qs(parsed.query)

        if path == '/api/poll':
            self.handle_poll(query)
        elif path == '/api/join':
            self.handle_join(query)
        elif path == '/health':
            self.send_json({'status': 'ok', 'uptime': time.time()})
        else:
            # Serve static files from ./public/
            if path in ('/', '/index.html'):
                self.path = '/public/index.html'
            elif not path.startswith('/public/'):
                self.path = '/public' + path
            return SimpleHTTPRequestHandler.do_GET(self)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path   = parsed.path

        if path == '/api/send':
            length = int(self.headers.get('content-length', 0))
            raw    = self.rfile.read(length)
            try:
                body = json.loads(raw)
                self.handle_send(body)
            except (json.JSONDecodeError, ValueError):
                self.send_error(400, 'Invalid JSON')
        else:
            self.send_error(404)

    # ── API handlers ──────────────────────────

    def handle_poll(self, query):
        room     = query.get('room',     [''])[0].strip()
        since_id = int(query.get('since_id', ['0'])[0])

        if not room:
            self.send_json([])
            return

        with _lock:
            msgs = CHATS.get(room, [])
            # FIX #2: filter by id strictly greater than since_id
            # Because IDs are now true monotonic ints, this is always correct
            new_msgs = [m for m in msgs if m['id'] > since_id]

        self.send_json(new_msgs)

    def handle_join(self, query):
        username = query.get('username', [''])[0].strip()
        room     = query.get('room',     [''])[0].strip()

        if username and room:
            msg = {
                'id':        next_id(),
                'timestamp': time.strftime('%H:%M:%S'),
                'username':  'SYSTEM',
                'text':      f'{username} joined the room.',
                'type':      'system',
                '_ts':       time.time(),   # wall-clock for TTL cleanup
            }
            with _lock:
                if room not in CHATS:
                    CHATS[room] = []
                CHATS[room].append(msg)

        self.send_json({'status': 'ok'})

    def handle_send(self, body):
        room     = (body.get('room')     or '').strip()
        username = (body.get('username') or '').strip()
        text     = (body.get('text')     or '').strip()

        if not (room and username and text):
            self.send_error(400, 'Missing fields')
            return

        if len(text)     > 500: self.send_error(400, 'Message too long (max 500)');  return
        if len(username) > 30:  self.send_error(400, 'Username too long (max 30)');   return
        if len(room)     > 50:  self.send_error(400, 'Room name too long (max 50)');  return

        msg = {
            'id':        next_id(),            # FIX #1: unique monotonic id
            'timestamp': time.strftime('%H:%M:%S'),
            'username':  username,
            'text':      text,
            'type':      'chat',
            '_ts':       time.time(),          # wall-clock for TTL cleanup
        }

        with _lock:                            # FIX #3: thread-safe write
            if room not in CHATS:
                CHATS[room] = []

            CHATS[room].append(msg)

            # FIX #2: trim oldest messages if buffer is full
            # Clients always poll with since_id so trimming old messages is safe
            if len(CHATS[room]) > MAX_MESSAGES_PER_ROOM:
                excess = len(CHATS[room]) - MAX_MESSAGES_PER_ROOM
                del CHATS[room][:excess]

        self.send_json({'status': 'ok', 'id': msg['id']})

    # ── Utility ───────────────────────────────

    def send_json(self, data):
        payload = json.dumps(data).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')   # allow cross-origin clients
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def send_error(self, code, message=None):
        """Override to return JSON errors instead of HTML."""
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        payload = json.dumps({'error': message or str(code)}).encode('utf-8')
        self.wfile.write(payload)


# ──────────────────────────────────────────────
# Background cleanup task — prevents RAM growth
# ──────────────────────────────────────────────
def _cleanup_worker():
    """Every 30 min, drop individual messages older than MESSAGE_TTL_SECONDS.
    Rooms are NEVER fully deleted just because they went quiet — messages
    persist until TTL expires so latecomers still see history."""
    while True:
        time.sleep(1800)   # run every 30 minutes
        cutoff = time.time() - MESSAGE_TTL_SECONDS
        with _lock:
            for room in list(CHATS.keys()):
                # Only drop messages whose _ts (wall clock) is older than TTL
                CHATS[room] = [
                    m for m in CHATS[room]
                    if m.get('_ts', time.time()) > cutoff
                ]
                # Delete the room key only once the message list is empty AND TTL has passed
                # (if list is empty, the room was truly stale — no messages in 24h)
                if not CHATS[room]:
                    del CHATS[room]


# ──────────────────────────────────────────────
# Threading server — one thread per connection
# ──────────────────────────────────────────────
class ThreadingServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads      = True


# ──────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────
if __name__ == '__main__':
    cleanup_thread = threading.Thread(target=_cleanup_worker, daemon=True)
    cleanup_thread.start()

    print(f"[anon-term-chat] Server starting on http://0.0.0.0:{PORT}")
    print(f"[anon-term-chat] Max messages per room: {MAX_MESSAGES_PER_ROOM}")
    try:
        with ThreadingServer(('', PORT), ChatRequestHandler) as httpd:
            httpd.serve_forever()
    except KeyboardInterrupt:
        print('\n[anon-term-chat] Shutting down cleanly.')
