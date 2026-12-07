# Local stand-in for the app's /api/public/worker/<action>, for testing worker.py only.
import json, sys, threading, uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
STATE = {'jobs': [], 'pages': {}, 'inv': {}, 'spend': 0.0, 'budget': float(sys.argv[2]) if len(sys.argv) > 2 else 5.0, 'calls': []}
TOKEN = 'test-token'
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        if self.headers.get('Authorization') != f'Bearer {TOKEN}':
            return self._send({'error': 'unauthorized'}, 401)
        act = self.path.rsplit('/', 1)[1]
        b = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
        STATE['calls'].append(act)
        if act == 'claim':
            j = next((j for j in STATE['jobs'] if j['status'] == 'queued' and j['kind'] == b['kind']), None)
            if j: j['status'] = 'claimed'
            return self._send({'job': j})
        if act == 'enqueue':
            for p in b['payloads']: STATE['jobs'].append({'id': str(uuid.uuid4()), 'kind': b['kind'], 'payload': p, 'status': 'queued'})
            return self._send({'ok': True})
        if act == 'put_pages':
            for p in b['pages']: STATE['pages'][(b['inventory_id'], p['page_no'])] = p
            return self._send({'ok': True})
        if act == 'update_inventory':
            STATE['inv'].setdefault(b['inventory_id'], {}).update(b); return self._send({'ok': True})
        if act == 'record_cost':
            STATE['spend'] += b['amount_usd']; return self._send({'ok': True})
        if act == 'budget':
            return self._send({'remaining_usd': max(0, STATE['budget'] - STATE['spend'])})
        if act == 'complete':
            for j in STATE['jobs']:
                if j['id'] == b['job_id']: j['status'] = b['status']; j['error'] = b.get('error')
            return self._send({'ok': True})
        return self._send({'error': 'unknown'}, 404)
    def do_GET(self):
        self._send({k: (v if k != 'pages' else {f'{a}:{n}': {**p, 'text': p['text'][:300]} for (a, n), p in v.items()}) for k, v in STATE.items()})
    def _send(self, o, code=200):
        d = json.dumps(o, default=str).encode(); self.send_response(code)
        self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d)
srv = HTTPServer(('127.0.0.1', int(sys.argv[1])), H)
STATE['jobs'] = json.load(open('mock_jobs.json'))
srv.serve_forever()
