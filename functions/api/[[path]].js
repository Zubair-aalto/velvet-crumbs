/**
 * Velvet Crumbs owner API for Cloudflare Pages Functions.
 * Same endpoints as server.py; data lives in the KV namespace bound as `VC`.
 *
 *   GET  /api/status                -> {paused, message, freeFrom, deliveryFee}
 *   POST /api/coupon {code}         -> {ok, code, percent} | {ok:false}
 *   POST /api/login {password}      -> {token}
 *   POST /api/logout
 *   GET  /api/admin/settings
 *   PUT  /api/admin/settings
 *   POST /api/admin/password {current, new}
 *
 * Setup (Cloudflare dashboard > your Pages project > Settings):
 *   - Bindings: KV namespace, variable name VC
 *   - Variables and secrets: OWNER_PASSWORD (type "Secret") = the first owner password
 * After the owner changes the password in the panel, the new one (hashed) is kept in KV
 * and OWNER_PASSWORD is no longer used.
 */

const DEFAULTS = {
  paused: false,
  message: 'We are taking a short baking break. New orders open again soon. Thank you for your patience!',
  freeFrom: 24.99,
  deliveryFee: 5.0,
  coupons: [],
};
const SESSION_TTL = 12 * 3600;
const CODE_RE = /^[A-Z0-9_-]{2,24}$/;
const enc = new TextEncoder();

const json = (status, obj, extra = {}) =>
  new Response(JSON.stringify(obj), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', ...extra },
  });

async function loadSettings(env) {
  const s = (await env.VC.get('settings', 'json')) || {};
  return { ...DEFAULTS, ...s };
}

const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
async function pbkdf2(pw, saltHex) {
  const key = await crypto.subtle.importKey('raw', enc.encode(pw), 'PBKDF2', false, ['deriveBits']);
  const salt = new Uint8Array(saltHex.match(/../g).map((h) => parseInt(h, 16)));
  return hex(await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: 100000 }, key, 256));
}
async function sameText(a, b) {
  // compare via fixed-length digests so timing does not depend on where they differ
  const [x, y] = await Promise.all([crypto.subtle.digest('SHA-256', enc.encode(a)), crypto.subtle.digest('SHA-256', enc.encode(b))]);
  const u = new Uint8Array(x), v = new Uint8Array(y);
  let d = 0;
  for (let i = 0; i < u.length; i++) d |= u[i] ^ v[i];
  return d === 0;
}
async function checkPassword(env, pw) {
  const owner = await env.VC.get('owner', 'json');
  if (owner) return sameText(await pbkdf2(pw, owner.salt), owner.hash);
  if (!env.OWNER_PASSWORD) return false;
  return sameText(pw, env.OWNER_PASSWORD);
}

const bearer = (req) => (req.headers.get('Authorization') || '').replace(/^Bearer\s+/, '').trim();
async function authed(env, req) {
  const tok = bearer(req);
  if (!tok || tok.length > 100) return false;
  const ok = await env.VC.get('sess:' + tok);
  if (ok) await env.VC.put('sess:' + tok, '1', { expirationTtl: SESSION_TTL });
  return !!ok;
}

function cleanSettings(current, body) {
  const s = { ...current };
  if ('paused' in body) s.paused = !!body.paused;
  if ('message' in body) s.message = String(body.message).slice(0, 400).trim();
  for (const [k, lo, hi] of [['freeFrom', 0, 1000], ['deliveryFee', 0, 100]]) {
    if (k in body) {
      const v = Math.round(Number(body[k]) * 100) / 100;
      if (!Number.isFinite(v) || v < lo || v > hi) throw new Error(`${k} out of range`);
      s[k] = v;
    }
  }
  if ('coupons' in body) {
    if (!Array.isArray(body.coupons)) throw new Error('Bad coupons');
    const seen = new Set();
    s.coupons = body.coupons.map((c) => {
      const code = String(c.code || '').trim().toUpperCase();
      const pct = Number(c.percent);
      if (!CODE_RE.test(code)) throw new Error(`Coupon code "${code}" must be 2-24 letters, numbers, - or _`);
      if (!(pct >= 1 && pct <= 90)) throw new Error(`Coupon ${code}: discount must be between 1 and 90 %`);
      if (seen.has(code)) throw new Error(`Coupon ${code} is listed twice`);
      seen.add(code);
      return { code, percent: Math.round(pct * 10) / 10, active: c.active !== false };
    });
  }
  return s;
}

export async function onRequest({ request, env }) {
  if (!env.VC) return json(500, { error: 'Storage is not set up (KV binding VC is missing).' });
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, '');
  const method = request.method.toUpperCase();

  let body = {};
  if (method === 'POST' || method === 'PUT') {
    const raw = await request.text();
    if (raw.length > 20000) return json(413, { error: 'Request too large' });
    try {
      body = raw ? JSON.parse(raw) : {};
      if (!body || typeof body !== 'object' || Array.isArray(body)) throw 0;
    } catch {
      return json(400, { error: 'Bad request' });
    }
  }

  if (method === 'GET' && path === '/api/status') {
    const s = await loadSettings(env);
    return json(200, { paused: s.paused, message: s.message, freeFrom: s.freeFrom, deliveryFee: s.deliveryFee });
  }

  if (method === 'POST' && path === '/api/coupon') {
    const code = String(body.code || '').trim().toUpperCase();
    const c = (await loadSettings(env)).coupons.find((x) => x.active && x.code === code);
    return json(200, c ? { ok: true, code, percent: c.percent } : { ok: false });
  }

  if (method === 'POST' && path === '/api/login') {
    const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
    const failKey = 'fail:' + ip;
    const fails = Number((await env.VC.get(failKey)) || 0);
    if (fails >= 8) return json(429, { error: 'Too many attempts. Try again in 15 minutes.' });
    if (!(await checkPassword(env, String(body.password || '')))) {
      await env.VC.put(failKey, String(fails + 1), { expirationTtl: 900 });
      await new Promise((r) => setTimeout(r, 600));
      return json(401, { error: 'Wrong password.' });
    }
    const tok = hex(crypto.getRandomValues(new Uint8Array(32)));
    await env.VC.put('sess:' + tok, '1', { expirationTtl: SESSION_TTL });
    await env.VC.delete(failKey);
    return json(200, { token: tok });
  }

  if (!(await authed(env, request))) return json(401, { error: 'Please sign in again.' });

  if (method === 'GET' && path === '/api/admin/settings') return json(200, await loadSettings(env));

  if (method === 'PUT' && path === '/api/admin/settings') {
    let s;
    try {
      s = cleanSettings(await loadSettings(env), body);
    } catch (e) {
      return json(400, { error: e.message });
    }
    await env.VC.put('settings', JSON.stringify(s));
    return json(200, s);
  }

  if (method === 'POST' && path === '/api/logout') {
    await env.VC.delete('sess:' + bearer(request));
    return json(200, { ok: true });
  }

  if (method === 'POST' && path === '/api/admin/password') {
    if (!(await checkPassword(env, String(body.current || '')))) return json(400, { error: 'Current password is wrong.' });
    const next = String(body.new || '');
    if (next.length < 8) return json(400, { error: 'New password needs at least 8 characters.' });
    const salt = hex(crypto.getRandomValues(new Uint8Array(16)));
    await env.VC.put('owner', JSON.stringify({ salt, hash: await pbkdf2(next, salt) }));
    // sign out the session that changed it; other sessions expire on their own
    await env.VC.delete('sess:' + bearer(request));
    return json(200, { ok: true });
  }

  return json(404, { error: 'Not found' });
}
