import http.server
import socketserver
import json
import time
import urllib.parse
from http.server import SimpleHTTPRequestHandler
import os

# Configuration
PORT = 8000
# In-memory store: { "room_name": [ {timestamp, username, text, id} ] }
CHATS = {}
# System events can also be messages
# We need a way to cleanup old messages or just keep them in memory (user said "nothing will store", implying persistence, but RAM is fine)
# To prevent RAM explosion, maybe limit per room? user didn't specify, but "nothing will store" suggests ephemeral.

class ChatRequestHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        query = urllib.parse.parse_qs(parsed_path.query)

        if path == '/api/poll':
            self.handle_poll(query)
        elif path == '/api/join':
            self.handle_join(query)
        else:
            # Sort of hacky, serve public files from ./public
            # The CWD is ./anon-term-chat, public is inside
            if path == '/' or path == '/index.html':
                 self.path = '/public/index.html'
            elif path.startswith('/public/'):
                 pass # already good
            else:
                 # try to find in public
                 self.path = '/public' + path
            
            return SimpleHTTPRequestHandler.do_GET(self)

    def do_POST(self):
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        
        if path == '/api/send':
            length = int(self.headers.get('content-length', 0))
            data = self.rfile.read(length)
            try:
                body = json.loads(data)
                self.handle_send(body)
            except Exception as e:
                self.send_error(400, "Invalid JSON")
        else:
            self.send_error(404)

    def handle_poll(self, query):
        room = query.get('room', [''])[0]
        since_id = int(query.get('since_id', ['0'])[0])
        
        if not room:
            self.send_json([])
            return

        if room not in CHATS:
            CHATS[room] = []

        # Return messages with id > since_id
        # Simple optimization: if since_id is close to end, simple slice
        # Ideally we iterate reversed or maintain index. For MVP list is fine.
        new_msgs = [m for m in CHATS[room] if m['id'] > since_id]
        
        self.send_json(new_msgs)

    def handle_join(self, query):
        username = query.get('username', [''])[0]
        room = query.get('room', [''])[0]
        
        if username and room:
            if room not in CHATS:
                CHATS[room] = []
            
            # Add system message
            msg = {
                'id': int(time.time() * 1000),
                'timestamp': time.strftime('%H:%M:%S'),
                'username': 'SYSTEM',
                'text': f'{username} joined the room.',
                'type': 'system'
            }
            CHATS[room].append(msg)
            
        self.send_json({'status': 'ok'})

    def handle_send(self, body):
        room = body.get('room')
        username = body.get('username')
        text = body.get('text')
        
        # Security: Input validation
        if not (room and username and text):
            self.send_error(400, "Missing fields")
            return
            
        if len(text) > 500:
             self.send_error(400, "Message too long (max 500 chars)")
             return
             
        if len(username) > 30:
             self.send_error(400, "Username too long (max 30 chars)")
             return
             
        if len(room) > 30:
             self.send_error(400, "Room name too long (max 30 chars)")
             return
             
        if room not in CHATS:
            CHATS[room] = []
            
        # Security: Rate limiting (simple)
        # In a real app we'd track per IP. Here we just limit buffer size per room to avoid OOM
        if len(CHATS[room]) > 100:
            CHATS[room].pop(0) # Keep last 100 messages
            
        msg = {
            'id': int(time.time() * 1000), # Simple ID based on time
            'timestamp': time.strftime('%H:%M:%S'),
            'username': username, # Stored as sent, frontend must escape
            'text': text,         # Stored as sent, frontend must escape
            'type': 'chat'
        }
        CHATS[room].append(msg)
        self.send_json({'status': 'ok'})

    def send_json(self, data):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode('utf-8'))

# Threading server to handle concurrent polls
class ThreadingServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

if __name__ == '__main__':
    # Ensure public dir exists (it should)
    print(f"Server starting on http://localhost:{PORT}")
    try:
        with ThreadingServer(("", PORT), ChatRequestHandler) as httpd:
            httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
