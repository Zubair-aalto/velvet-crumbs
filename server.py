#!/usr/bin/env python3
"""Velvet Crumbs site server: serves the website and a small owner API.

Run:  python3 server.py [port]        (default port 5391)

Public API
  GET  /api/status               -> {paused, message, freeFrom, deliveryFee}
  POST /api/coupon {code}        -> {ok, code, percent} or {ok:false}
Owner API (Authorization: Bearer <token>)
  POST /api/login {password}     -> {token}
  POST /api/logout
  GET  /api/admin/settings       -> full settings incl. coupons
  PUT  /api/admin/settings       -> save settings
  POST /api/admin/password {current, new}

Data lives in ./data (settings.json, owner.json). On first start, a random
owner password is generated and written to OWNER-PASSWORD.txt. Sign in with
it, change it in the owner panel, then delete that file.
"""
import hashlib, hmac, json, os, posixpath, re, secrets, sys, threading, time
from urllib.parse import unquote
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')
SETTINGS = os.path.join(DATA, 'settings.json')
OWNER = os.path.join(DATA, 'owner.json')
PW_NOTE = os.path.join(ROOT, 'OWNER-PASSWORD.txt')

DEFAULTS = {
    'paused': False,
    'message': 'We are taking a short baking break. New orders open again soon. Thank you for your patience!',
    'freeFrom': 24.99,
    'deliveryFee': 3.90,
    'coupons': [],   # [{code, percent, active}]
}
SESSION_TTL = 12 * 3600
lock = threading.Lock()
sessions = {}        # token -> expiry
fails = {}           # ip -> [count, first_ts]

# ---------- storage ----------
def read_json(path, fallback):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return fallback

def write_json(path, obj):
    os.makedirs(DATA, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)

def load_settings():
    s = dict(DEFAULTS)
    s.update(read_json(SETTINGS, {}))
    return s

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), 200_000).hex()
    return {'salt': salt, 'hash': h}

def check_pw(pw):
    o = read_json(OWNER, None)
    if not o:
        return False
    return hmac.compare_digest(hash_pw(pw, o['salt'])['hash'], o['hash'])

def ensure_owner():
    if os.path.exists(OWNER):
        return
    pw = secrets.token_urlsafe(9)
    write_json(OWNER, hash_pw(pw))
    with open(PW_NOTE, 'w', encoding='utf-8') as f:
        f.write('Velvet Crumbs owner panel: /owner.html\n'
                f'First-time password: {pw}\n\n'
                'Sign in, change the password under "Password", then delete this file.\n')
    print(f'Owner password created and saved to {PW_NOTE}')

# ---------- validation ----------
CODE_RE = re.compile(r'^[A-Z0-9_-]{2,24}$')

def clean_settings(body):
    s = load_settings()
    if 'paused' in body:
        s['paused'] = bool(body['paused'])
    if 'message' in body:
        s['message'] = str(body['message'])[:400].strip()
    for k, lo, hi in (('freeFrom', 0, 1000), ('deliveryFee', 0, 100)):
        if k in body:
            v = round(float(body[k]), 2)
            if not lo <= v <= hi:
                raise ValueError(f'{k} out of range')
            s[k] = v
    if 'coupons' in body:
        out, seen = [], set()
        for c in body['coupons']:
            code = str(c.get('code', '')).strip().upper()
            pct = float(c.get('percent', 0))
            if not CODE_RE.match(code):
                raise ValueError(f'Coupon code "{code}" must be 2-24 letters, numbers, - or _')
            if not 1 <= pct <= 90:
                raise ValueError(f'Coupon {code}: discount must be between 1 and 90 %')
            if code in seen:
                raise ValueError(f'Coupon {code} is listed twice')
            seen.add(code)
            out.append({'code': code, 'percent': round(pct, 1), 'active': bool(c.get('active', True))})
        s['coupons'] = out
    return s

# ---------- http ----------
BLOCKED = ('/data', '/server.py', '/owner-password.txt', '/.')

def clean_path(raw):
    return posixpath.normpath(unquote(raw.split('?')[0].split('#')[0])).lower()

def blocked(raw):
    p = clean_path(raw)
    return any(p == b or p.startswith(b + '/') or (b == '/.' and p.startswith(b)) for b in BLOCKED) or p.startswith('/data')

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):
        if '/api/' in (self.path or ''):
            sys.stderr.write('%s %s\n' % (self.address_string(), fmt % args))

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        if self.path.startswith('/api/') or self.path.split('?')[0].endswith('.html') or self.path == '/':
            self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def send_json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > 20_000:
            raise ValueError('Request too large')
        return json.loads(self.rfile.read(n) or b'{}')

    def authed(self):
        tok = (self.headers.get('Authorization') or '').removeprefix('Bearer ').strip()
        with lock:
            exp = sessions.get(tok)
            if exp and exp > time.time():
                sessions[tok] = time.time() + SESSION_TTL
                return True
            sessions.pop(tok, None)
        return False

    # static + GET api
    def do_GET(self):
        if blocked(self.path):
            return self.send_error(404)
        p = clean_path(self.path)
        if p == '/api/status':
            s = load_settings()
            return self.send_json(200, {k: s[k] for k in ('paused', 'message', 'freeFrom', 'deliveryFee')})
        if p == '/api/admin/settings':
            if not self.authed():
                return self.send_json(401, {'error': 'Please sign in again.'})
            return self.send_json(200, load_settings())
        if p.startswith('/api/'):
            return self.send_json(404, {'error': 'Not found'})
        return super().do_GET()

    def do_HEAD(self):
        p = clean_path(self.path)
        if blocked(self.path) or p.startswith('/api/'):
            return self.send_error(404)
        return super().do_HEAD()

    def do_POST(self):
        p = self.path.split('?')[0]
        try:
            b = self.body()
        except ValueError:
            return self.send_json(400, {'error': 'Bad request'})
        if p == '/api/coupon':
            code = str(b.get('code', '')).strip().upper()
            for c in load_settings()['coupons']:
                if c['active'] and c['code'] == code:
                    return self.send_json(200, {'ok': True, 'code': code, 'percent': c['percent']})
            return self.send_json(200, {'ok': False})
        if p == '/api/login':
            ip = self.client_address[0]
            with lock:
                n, t0 = fails.get(ip, [0, time.time()])
                if time.time() - t0 > 900:
                    n, t0 = 0, time.time()
                if n >= 8:
                    return self.send_json(429, {'error': 'Too many attempts. Try again in 15 minutes.'})
            if not check_pw(str(b.get('password', ''))):
                with lock:
                    fails[ip] = [n + 1, t0]
                time.sleep(0.6)
                return self.send_json(401, {'error': 'Wrong password.'})
            tok = secrets.token_urlsafe(32)
            with lock:
                fails.pop(ip, None)
                sessions[tok] = time.time() + SESSION_TTL
            return self.send_json(200, {'token': tok})
        if not self.authed():
            return self.send_json(401, {'error': 'Please sign in again.'})
        if p == '/api/logout':
            tok = (self.headers.get('Authorization') or '').removeprefix('Bearer ').strip()
            with lock:
                sessions.pop(tok, None)
            return self.send_json(200, {'ok': True})
        if p == '/api/admin/password':
            if not check_pw(str(b.get('current', ''))):
                return self.send_json(400, {'error': 'Current password is wrong.'})
            new = str(b.get('new', ''))
            if len(new) < 8:
                return self.send_json(400, {'error': 'New password needs at least 8 characters.'})
            write_json(OWNER, hash_pw(new))
            with lock:
                sessions.clear()
            if os.path.exists(PW_NOTE):
                os.remove(PW_NOTE)
            return self.send_json(200, {'ok': True})
        return self.send_json(404, {'error': 'Not found'})

    def do_PUT(self):
        if self.path.split('?')[0] != '/api/admin/settings':
            return self.send_json(404, {'error': 'Not found'})
        if not self.authed():
            return self.send_json(401, {'error': 'Please sign in again.'})
        try:
            s = clean_settings(self.body())
        except (ValueError, TypeError) as e:
            return self.send_json(400, {'error': str(e)})
        with lock:
            write_json(SETTINGS, s)
        return self.send_json(200, s)


if __name__ == '__main__':
    ensure_owner()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get('PORT', 5391))
    print(f'Velvet Crumbs on http://localhost:{port}  (owner panel: /owner.html)')
    ThreadingHTTPServer(('', port), Handler).serve_forever()
