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

   Limits: 60 requests an hour per IP for each action, 10 wrong passwords lock an account for
   15 minutes, 3 new accounts a day per IP, 1 MB per blob. */

const MAX_BLOB = 1_000_000;
const USER_RX = /^[a-z0-9][a-z0-9._-]{2,31}$/;
const HEX64 = /^[0-9a-f]{64}$/;

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: {"content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff"}});
const fail = (status, error) => json({ok: false, error}, status);

const enc = new TextEncoder();
const hex = buf => [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
async function sha256(text) { return hex(await crypto.subtle.digest("SHA-256", enc.encode(text))); }
function sameHex(a, b) { if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false; let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return d === 0; }

async function bump(kv, key, ttl, max) {
  const n = parseInt(await kv.get(key) || "0", 10) + 1;
  await kv.put(key, String(n), {expirationTtl: ttl});
  return n > max;
}

async function readBody(request) {
  const len = parseInt(request.headers.get("content-length") || "0", 10);
  if (len > MAX_BLOB + 4096) return null;
  const text = await request.text();
  if (text.length > MAX_BLOB + 4096) return null;
  try { const b = JSON.parse(text); return b && typeof b === "object" && !Array.isArray(b) ? b : null; } catch (e) { return null; }
}

async function checkAuth(kv, user, authKey) {
  const rec = JSON.parse(await kv.get("u:" + user) || "null");
  if (!rec) return {status: 404, error: "no such account"};
  if (await kv.get("lock:" + user)) return {status: 429, error: "too many wrong passwords; try again in 15 minutes"};
  if (!sameHex(await sha256(rec.salt + authKey), rec.hash)) {
    if (await bump(kv, "fail:" + user, 900, 9)) await kv.put("lock:" + user, "1", {expirationTtl: 900});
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
  if (!["register", "pull", "push", "delete"].includes(action)) return fail(404, "unknown action");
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
  const a = await checkAuth(kv, user, authKey);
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
  if (action === "delete") {
    await kv.delete("b:" + user);
    await kv.delete("u:" + user);
    return json({ok: true});
  }
  return fail(404, "unknown action");
}
