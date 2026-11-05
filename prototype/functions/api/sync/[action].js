/* Pipstock cloud sync (Cloudflare Pages Function, KV binding "SYNC").

   End-to-end encrypted: the browser derives two keys from username + password. One encrypts
   the data (never sent); the other ("authKey") proves the account. The server stores only a
   salted hash of authKey and the encrypted blob, so it can neither read the data nor recover a
   forgotten password.

   POST /api/sync/register {user, authKey}            -> {ok, ver:0}
   POST /api/sync/pull     {user, authKey}            -> {ok, ver, blob|null, updated}
   POST /api/sync/push     {user, authKey, blob, base} -> {ok, ver}   (409 if base is not the current version)
   POST /api/sync/delete   {user, authKey}            -> {ok}
   GET  /api/sync/ping                                -> {ok, ready}
   POST /api/sync/license  {user, authKey, code}      -> {ok, plan:{p, exp}}  ties a Premium code to this account
   POST /api/sync/plan     {user, authKey}            -> {ok, plan:{p, exp}|null}

   Premium codes (PS1.payload.signature, made by engine/tools/license.py) are checked against the
   public key below. A code can be used by one account only; using it again from that account
   changes nothing. Its length is added to any Premium time the account still has, so an early
   renewal loses nothing. The account record keeps {p, exp}; every device signed in to it gets
   Premium from here, so a code passed to someone else does not work for them.

   Limits: 60 requests an hour per IP for each action; 10 wrong passwords lock the username for
   that network for 15 minutes (50 from anywhere stop all guesses; the right password still
   works); an unknown username gets the
   same answer as a wrong password; 3 new accounts a day per IP; 1 MB per blob. */

const MAX_BLOB = 1_000_000;
const USER_RX = /^[a-z0-9][a-z0-9._-]{2,31}$/;
const HEX64 = /^[0-9a-f]{64}$/;
const LICENSE_PUB = "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEsasxR79dHbowblWP7bJRmI2P4PprUkUboTRohEGvw7hpHBNYWEbVMTZHpq2f/leLQwvlbw3DnFOhIa2sm22bWA==";   // must equal LIC.pub in index.html
const CODE_RX = /^PS1\.([A-Za-z0-9_-]{10,400})\.([A-Za-z0-9_-]{86})$/;
const PLANS = ["month", "year", "student"];

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: {"content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff"}});
const fail = (status, error) => json({ok: false, error}, status);

const enc = new TextEncoder();
const hex = buf => [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
async function sha256(text) { return hex(await crypto.subtle.digest("SHA-256", enc.encode(text))); }
function sameHex(a, b) { if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false; let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return d === 0; }

// Counts one request; true when over the limit. Once over, it stops writing, so a flood of refused
// requests cannot use up the day's KV writes and take the service down for everyone.
async function bump(kv, key, ttl, max) {
  const n = parseInt(await kv.get(key) || "0", 10) + 1;
  if (n > max + 1) return true;
  await kv.put(key, String(n), {expirationTtl: ttl});
  return n > max;
}

// Reads at most `cap` bytes, so a huge or endless body is cut off instead of filling memory.
async function readCapped(request, cap) {
  const len = parseInt(request.headers.get("content-length") || "0", 10);
  if (len > cap || !request.body) return len > cap ? null : "";
  const reader = request.body.getReader(), parts = [];
  let size = 0;
  for (;;) {
    const {done, value} = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > cap) { try { await reader.cancel(); } catch (e) {} return null; }
    parts.push(value);
  }
  const all = new Uint8Array(size);
  let at = 0;
  for (const p of parts) { all.set(p, at); at += p.byteLength; }
  return new TextDecoder().decode(all);
}

// The network an address belongs to: /24 for IPv4, /64 for IPv6 (written out in full first,
// so "2001:db8::1" and "2001:db8:0:0::2" count as the same network).
function netOf(ip) {
  if (!ip.includes(":")) return ip.split(".").slice(0, 3).join(".");
  const [head, tail] = ip.toLowerCase().split("::");
  const h = head ? head.split(":") : [], t = tail !== undefined && tail ? tail.split(":") : [];
  const full = tail !== undefined ? [...h, ...Array(Math.max(0, 8 - h.length - t.length)).fill("0"), ...t] : h;
  return full.slice(0, 4).map(x => x.replace(/^0+(?=.)/, "")).join(":");
}

const unb64 = t => Uint8Array.from(atob(t.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - t.length % 4) % 4)), c => c.charCodeAt(0));

// The payload of a correctly signed code, or null.
async function codeCheck(code, pub) {
  const m = CODE_RX.exec(code);
  if (!m) return null;
  try {
    const key = await crypto.subtle.importKey("spki", unb64(pub), {name: "ECDSA", namedCurve: "P-256"}, false, ["verify"]);
    if (!await crypto.subtle.verify({name: "ECDSA", hash: "SHA-256"}, key, unb64(m[2]), enc.encode("PS1." + m[1]))) return null;
    const p = JSON.parse(new TextDecoder().decode(unb64(m[1])));
    if (!p || !PLANS.includes(p.p) || !Number.isInteger(p.iat) || !Number.isInteger(p.exp) || p.exp <= p.iat || !/^[0-9a-f]{8,32}$/.test(String(p.id))) return null;
    return p;
  } catch (e) { return null; }
}
const planOut = rec => rec.lic && rec.lic.exp * 1000 > Date.now() ? {p: rec.lic.p, exp: rec.lic.exp} : null;

async function readBody(request) {
  const text = await readCapped(request, MAX_BLOB + 4096);
  if (text === null) return null;
  try { const b = JSON.parse(text); return b && typeof b === "object" && !Array.isArray(b) ? b : null; } catch (e) { return null; }
}

// The same answer for an unknown username and a wrong password, so nobody can find out which
// usernames exist. 10 wrong passwords from one network lock the username there for 15 minutes;
// 50 from anywhere stop all further guesses, but the right password still works.
async function checkAuth(kv, user, authKey, ip) {
  const net = netOf(ip), locked = "too many wrong passwords; try again in 15 minutes";
  if (await kv.get("lock:" + user + ":" + net)) return {status: 429, error: locked};
  const rec = JSON.parse(await kv.get("u:" + user) || "null");
  const ok = rec && sameHex(await sha256(rec.salt + authKey), rec.hash);
  // the account-wide lock stops guessing but lets the right key through, so strangers cannot lock the owner out
  if (!ok && await kv.get("lock:" + user)) return {status: 429, error: locked};
  if (!ok) {
    if (await bump(kv, "fail:" + user + ":" + net, 900, 9)) await kv.put("lock:" + user + ":" + net, "1", {expirationTtl: 900});
    if (await bump(kv, "fail:" + user, 900, 49)) await kv.put("lock:" + user, "1", {expirationTtl: 900});
    return {status: 401, error: "wrong username or password"};
  }
  return {rec};
}

export async function onRequest(context) {
  const {request, env, params} = context;
  const action = String(params.action || "");
  const kv = env.SYNC;
  if (action === "ping" && request.method === "GET") return json({ok: true, ready: !!kv});
  if (!kv) return fail(503, "sync is not set up on this site");
  if (request.method !== "POST") return fail(405, "use POST");
  if (!["register", "pull", "push", "delete", "license", "plan"].includes(action)) return fail(404, "unknown action");
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  if (await bump(kv, `rl:${action}:${ip}:${Math.floor(Date.now() / 3.6e6)}`, 3700, 60)) return fail(429, "too many requests; try again later");
  const body = await readBody(request);
  if (!body) return fail(400, "bad request");
  const user = String(body.user || "").trim().toLowerCase();
  const authKey = String(body.authKey || "").toLowerCase();
  if (!USER_RX.test(user) || !HEX64.test(authKey)) return fail(400, "bad username or key");

  if (action === "register") {
    if (await kv.get("u:" + user)) return fail(409, "this username is taken");
    if (await bump(kv, `new:${ip}:${new Date().toISOString().slice(0, 10)}`, 90000, 3)) return fail(429, "too many new accounts today");
    const salt = hex(crypto.getRandomValues(new Uint8Array(16)));
    await kv.put("u:" + user, JSON.stringify({salt, hash: await sha256(salt + authKey), created: new Date().toISOString(), ver: 0, updated: null, size: 0}));
    return json({ok: true, ver: 0});
  }
  const a = await checkAuth(kv, user, authKey, ip);
  if (!a.rec) return fail(a.status, a.error);
  const rec = a.rec;
  if (action === "pull") return json({ok: true, ver: rec.ver, updated: rec.updated, blob: rec.ver ? await kv.get("b:" + user) : null});
  if (action === "push") {
    const blob = body.blob;
    if (typeof blob !== "string" || !blob || blob.length > MAX_BLOB) return fail(413, "the data is too large or empty");
    if (Number(body.base) !== rec.ver) return json({ok: false, error: "changed on another device", ver: rec.ver}, 409);
    rec.ver += 1; rec.updated = new Date().toISOString(); rec.size = blob.length;
    await kv.put("b:" + user, blob);
    await kv.put("u:" + user, JSON.stringify(rec));
    return json({ok: true, ver: rec.ver, updated: rec.updated});
  }
  if (action === "plan") return json({ok: true, plan: planOut(rec)});
  if (action === "license") {
    const p = await codeCheck(String(body.code || "").replace(/\s+/g, ""), env.LICENSE_PUB || LICENSE_PUB);
    if (!p) return fail(400, "this code is not valid");
    const now = Math.floor(Date.now() / 1000);
    if (p.exp <= now) return fail(410, "this code has expired");
    const key = "lic:" + p.id;
    const used = JSON.parse(await kv.get(key) || "null");
    if (used && used.user !== user) return fail(409, "this code is already used by another account");
    if (used) {   // the same account again: nothing is added; a lost account record gets its time back
      if (!rec.lic || rec.lic.exp < used.exp) { rec.lic = {p: used.p, exp: used.exp}; await kv.put("u:" + user, JSON.stringify(rec)); }
      return json({ok: true, plan: planOut(rec), again: true});
    }
    const exp = Math.max(now, rec.lic && rec.lic.exp || 0) + (p.exp - p.iat);
    await kv.put(key, JSON.stringify({user, p: p.p, exp, at: new Date().toISOString()}));   // kept even if the account is deleted, so the code stays used
    rec.lic = {p: p.p, exp};
    await kv.put("u:" + user, JSON.stringify(rec));
    return json({ok: true, plan: planOut(rec)});
  }
  if (action === "delete") {
    await kv.delete("b:" + user);
    await kv.delete("u:" + user);
    return json({ok: true});
  }
  return fail(404, "unknown action");
}
