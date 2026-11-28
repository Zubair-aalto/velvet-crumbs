#!/usr/bin/env python3
"""Velvet Crumbs site server: serves the website and a small owner API.

Local:          python3 server.py [port]          (default port 5391)
PythonAnywhere: the WSGI file imports `application` from this module
                (tools/pythonanywhere_setup.py writes it for you).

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
it and change it in the owner panel; the file is then deleted.
"""
import hashlib, hmac, json, mimetypes, os, posixpath, re, secrets, sys, threading, time
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')
SETTINGS = os.path.join(DATA, 'settings.json')
OWNER = os.path.join(DATA, 'owner.json')
PW_NOTE = os.path.join(ROOT, 'OWNER-PASSWORD.txt')

DEFAULTS = {
    'paused': False,
    'message': 'We are taking a short baking break. New orders open again soon. Thank you for your patience!',
    'freeFrom': 24.99,
    'deliveryFee': 5.00,
    'coupons': [],   # [{code, percent, active}]
}
SESSION_TTL = 12 * 3600
# Pages on these sites may read /api/status and check coupons (the GitHub Pages copy of the site).
ALLOWED_ORIGINS = {'https://zubair-aalto.github.io'}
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
                'Sign in and change the password under "Password"; this file is then deleted.\n')
    print(f'Owner password created and saved to {PW_NOTE}', file=sys.stderr)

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

# ---------- auth ----------
def authed(auth_header):
    tok = (auth_header or '').removeprefix('Bearer ').strip()
    with lock:
        exp = sessions.get(tok)
        if exp and exp > time.time():
            sessions[tok] = time.time() + SESSION_TTL
            return True
        sessions.pop(tok, None)
    return False

# ---------- API: returns (status, json) ----------
def api(method, path, auth, body, ip):
    if method == 'GET' and path == '/api/status':
        s = load_settings()
        return 200, {k: s[k] for k in ('paused', 'message', 'freeFrom', 'deliveryFee')}
    if method == 'GET' and path == '/api/admin/settings':
        return (200, load_settings()) if authed(auth) else (401, {'error': 'Please sign in again.'})
    if method == 'PUT' and path == '/api/admin/settings':
        if not authed(auth):
            return 401, {'error': 'Please sign in again.'}
        try:
            s = clean_settings(body)
        except (ValueError, TypeError) as e:
            return 400, {'error': str(e)}
        with lock:
            write_json(SETTINGS, s)
        return 200, s
    if method != 'POST':
        return 404, {'error': 'Not found'}
    if path == '/api/coupon':
        code = str(body.get('code', '')).strip().upper()
        for c in load_settings()['coupons']:
            if c['active'] and c['code'] == code:
                return 200, {'ok': True, 'code': code, 'percent': c['percent']}
        return 200, {'ok': False}
    if path == '/api/login':
        with lock:
            n, t0 = fails.get(ip, [0, time.time()])
            if time.time() - t0 > 900:
                n, t0 = 0, time.time()
            if n >= 8:
                return 429, {'error': 'Too many attempts. Try again in 15 minutes.'}
        if not check_pw(str(body.get('password', ''))):
            with lock:
                fails[ip] = [n + 1, t0]
            time.sleep(0.6)
            return 401, {'error': 'Wrong password.'}
        tok = secrets.token_urlsafe(32)
        with lock:
            fails.pop(ip, None)
            sessions[tok] = time.time() + SESSION_TTL
        return 200, {'token': tok}
    if not authed(auth):
        return 401, {'error': 'Please sign in again.'}
    if path == '/api/logout':
        with lock:
            sessions.pop((auth or '').removeprefix('Bearer ').strip(), None)
        return 200, {'ok': True}
    if path == '/api/admin/password':
        if not check_pw(str(body.get('current', ''))):
            return 400, {'error': 'Current password is wrong.'}
        new = str(body.get('new', ''))
        if len(new) < 8:
            return 400, {'error': 'New password needs at least 8 characters.'}
        write_json(OWNER, hash_pw(new))
        with lock:
            sessions.clear()
        if os.path.exists(PW_NOTE):
            os.remove(PW_NOTE)
        return 200, {'ok': True}
    return 404, {'error': 'Not found'}

# ---------- static files ----------
BLOCKED = ('/data', '/server.py', '/owner-password.txt', '/tools', '/readme.md')

def clean_path(raw):
    p = posixpath.normpath('/' + unquote(raw.split('?')[0].split('#')[0]).lstrip('/'))
    return p

def is_blocked(p):
    low = p.lower()
    return any(low == b or low.startswith(b + '/') for b in BLOCKED) or '/.' in low

def static(p):
    if is_blocked(p):
        return None
    rel = p.lstrip('/') or 'index.html'
    full = os.path.realpath(os.path.join(ROOT, rel))
    if os.path.isdir(full):
        full = os.path.join(full, 'index.html')
    if not full.startswith(ROOT + os.sep) or not os.path.isfile(full):
        return None
    ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
    if ctype.startswith('text/') or ctype in ('application/javascript', 'application/json'):
        ctype += '; charset=utf-8'
    return full, ctype

# ---------- WSGI app ----------
STATUS = {200: '200 OK', 204: '204 No Content', 400: '400 Bad Request', 401: '401 Unauthorized',
          404: '404 Not Found', 405: '405 Method Not Allowed', 413: '413 Payload Too Large', 429: '429 Too Many Requests'}

def application(environ, start_response):
    method = environ.get('REQUEST_METHOD', 'GET').upper()
    p = clean_path(environ.get('PATH_INFO', '/') or '/')
    base = [('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'strict-origin-when-cross-origin')]

    if p.startswith('/api/'):
        origin = environ.get('HTTP_ORIGIN', '')
        cors = []
        if origin in ALLOWED_ORIGINS and p in ('/api/status', '/api/coupon'):
            cors = [('Access-Control-Allow-Origin', origin), ('Vary', 'Origin'),
                    ('Access-Control-Allow-Methods', 'GET, POST'), ('Access-Control-Allow-Headers', 'Content-Type')]
        if method == 'OPTIONS':
            start_response(STATUS[204], base + cors + [('Access-Control-Max-Age', '86400')])
            return [b'']
        try:
            n = int(environ.get('CONTENT_LENGTH') or 0)
        except ValueError:
            n = 0
        if n > 20_000:
            code, obj = 413, {'error': 'Request too large'}
        else:
            try:
                raw = environ['wsgi.input'].read(n) if n else b''
                body = json.loads(raw or b'{}')
                if not isinstance(body, dict):
                    raise ValueError
                fwd = environ.get('HTTP_X_REAL_IP') or (environ.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip())
                code, obj = api(method, p, environ.get('HTTP_AUTHORIZATION', ''), body, fwd or environ.get('REMOTE_ADDR', ''))
            except ValueError:
                code, obj = 400, {'error': 'Bad request'}
        b = json.dumps(obj).encode()
        start_response(STATUS.get(code, f'{code} Error'), base + cors + [
            ('Content-Type', 'application/json'), ('Content-Length', str(len(b))), ('Cache-Control', 'no-store')])
        return [b]

    if method not in ('GET', 'HEAD'):
        start_response(STATUS[405], base + [('Allow', 'GET, HEAD'), ('Content-Length', '0')])
        return [b'']
    found = static(p)
    if not found:
        b = b'Not found'
        start_response(STATUS[404], base + [('Content-Type', 'text/plain'), ('Content-Length', str(len(b)))])
        return [b] if method == 'GET' else [b'']
    full, ctype = found
    size = os.path.getsize(full)
    cache = 'no-cache' if ctype.startswith('text/html') else 'public, max-age=86400'
    start_response(STATUS[200], base + [('Content-Type', ctype), ('Content-Length', str(size)), ('Cache-Control', cache)])
    if method == 'HEAD':
        return [b'']
    with open(full, 'rb') as f:
        return [f.read()]

ensure_owner()

if __name__ == '__main__':
    from socketserver import ThreadingMixIn
    from wsgiref.simple_server import make_server, WSGIServer, WSGIRequestHandler

    class Server(ThreadingMixIn, WSGIServer):
        daemon_threads = True

    class Quiet(WSGIRequestHandler):
        def log_message(self, fmt, *args):
            if '/api/' in (self.path or ''):
                sys.stderr.write('%s %s\n' % (self.address_string(), fmt % args))

    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get('PORT', 5391))
    print(f'Velvet Crumbs on http://localhost:{port}  (owner panel: /owner.html)')
    make_server('', port, application, server_class=Server, handler_class=Quiet).serve_forever()
