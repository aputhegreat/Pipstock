/* Pipstock web push (Cloudflare Pages Function, KV binding "SYNC", shared with cloud sync).

   GET  /api/push/key                         -> {ok, key}  the VAPID public key (made on first use;
                                                 the private half stays in KV and is read only by the
                                                 sender in the site workflow, through the Cloudflare API)
   POST /api/push/subscribe   {sub, rules, lang} -> {ok, id}
   POST /api/push/unsubscribe {endpoint}         -> {ok}

   A subscription is stored with the alert rules it should get (the same rules the Alerts page
   sends to Telegram). Nothing else about the person is stored: no name, no portfolio.
   Limits: 30 requests an hour per network for all actions together, 10 new devices a day per network, 50 rules, endpoints only at the
   browser vendors' push services. */

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: {"content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff"}});
const fail = (status, error) => json({ok: false, error}, status);
const enc = new TextEncoder();
const hex = buf => [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
const b64u = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
async function sha256(text) { return hex(await crypto.subtle.digest("SHA-256", enc.encode(text))); }
async function bump(kv, key, ttl, max) {
  const n = parseInt(await kv.get(key) || "0", 10) + 1;
  if (n > max + 1) return true;   // already over: no more writes, so a flood cannot use up the KV quota
  await kv.put(key, String(n), {expirationTtl: ttl});
  return n > max;
}

// counted in the Cloudflare cache (free, no KV writes); KV only where there is no cache (tests)
async function hit(kv, key, ttl, max) {
  const c = globalThis.caches && globalThis.caches.default;
  if (!c) return bump(kv, key, ttl, max);
  const url = "https://ratelimit.pipstock.invalid/" + encodeURIComponent(key);
  const old = await c.match(url);
  const n = (old ? parseInt(await old.text(), 10) || 0 : 0) + 1;
  if (n > max + 1) return true;
  await c.put(url, new Response(String(n), {headers: {"cache-control": "max-age=" + ttl}}));
  return n > max;
}
// /24 for IPv4, /64 for IPv6, as in the sync function
function netOf(ip) {
  if (!ip.includes(":")) return ip.split(".").slice(0, 3).join(".");
  const [head, tail] = ip.toLowerCase().split("::");
  const h = head ? head.split(":") : [], t = tail !== undefined && tail ? tail.split(":") : [];
  const full = tail !== undefined ? [...h, ...Array(Math.max(0, 8 - h.length - t.length)).fill("0"), ...t] : h;
  return full.slice(0, 4).map(x => x.replace(/^0+(?=.)/, "")).join(":");
}
const b64uLen = t => { try { return atob(t.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - t.length % 4) % 4)); } catch (e) { return ""; } };

// push services of Chrome/Edge/Android, Firefox, Safari and Windows
const PUSH_HOST = /^(fcm\.googleapis\.com|android\.googleapis\.com|updates\.push\.services\.mozilla\.com|[a-z0-9-]+\.push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9.-]+\.notify\.windows\.com)$/;
const B64U = /^[A-Za-z0-9_-]+$/;
const SYM = /^[A-Z0-9&.\-]{1,20}$/;

function cleanSub(s) {
  if (!s || typeof s !== "object") return null;
  let u; try { u = new URL(String(s.endpoint || "")); } catch (e) { return null; }
  if (u.protocol !== "https:" || u.port || u.username || u.password || !PUSH_HOST.test(u.hostname) || u.href.length > 1000) return null;
  const k = s.keys || {}, p = String(k.p256dh || ""), a = String(k.auth || "");
  if (!B64U.test(p) || p.length < 80 || p.length > 100 || !B64U.test(a) || a.length < 16 || a.length > 32) return null;
  const pk = b64uLen(p), au = b64uLen(a);   // an uncompressed P-256 point (65 bytes, starting 0x04) and a 16-byte secret
  if (pk.length !== 65 || pk.charCodeAt(0) !== 4 || au.length !== 16) return null;
  return {endpoint: u.href, keys: {p256dh: p, auth: a}};
}

function cleanRules(rules) {
  const num = v => (typeof v === "number" && isFinite(v) && v > 0 ? v : null);
  return (Array.isArray(rules) ? rules : []).filter(r => r && typeof r === "object").map(r => {
    const sym = String(r.sym || "").toUpperCase();
    if (!SYM.test(sym)) return null;
    const o = {sym, above: num(r.above), below: num(r.below), move: num(r.move) && r.move <= 50 ? r.move : null, news: r.news === true, signals: r.signals === true};
    return o.above || o.below || o.move || o.news || o.signals ? o : null;
  }).filter(Boolean).slice(0, 50);
}

async function vapidKey(kv) {
  const have = JSON.parse(await kv.get("push:vapid") || "null");
  if (have && have.pub) return have.pub;
  const k = await crypto.subtle.generateKey({name: "ECDSA", namedCurve: "P-256"}, true, ["sign", "verify"]);
  const pub = b64u(await crypto.subtle.exportKey("raw", k.publicKey)), jwk = await crypto.subtle.exportKey("jwk", k.privateKey);
  // a second request racing this one may write its own pair; read back whichever won so every browser gets the same key
  await kv.put("push:vapid", JSON.stringify({pub, d: jwk.d, created: new Date().toISOString()}));
  return JSON.parse(await kv.get("push:vapid")).pub;
}

export async function onRequest(context) {
  const {request, env, params} = context;
  const action = String(params.action || "");
  const kv = env.SYNC;
  if (!kv) return fail(503, "push is not set up on this site");
  if (!["key", "subscribe", "unsubscribe"].includes(action)) return fail(404, "unknown action");
  if (request.method !== (action === "key" ? "GET" : "POST")) return fail(405, action === "key" ? "use GET" : "use POST");   // before counting, so wrong methods cost nothing
  const net = netOf(request.headers.get("cf-connecting-ip") || "unknown");
  if (await hit(kv, `rl:push:${net}:${Math.floor(Date.now() / 3.6e6)}`, 3700, 30)) return fail(429, "too many requests; try again later");
  if (action === "key") {
    return json({ok: true, key: await vapidKey(kv)});
  }
  const len = parseInt(request.headers.get("content-length") || "0", 10);
  if (len > 20000) return fail(413, "too large");
  let text = "";
  if (request.body) {   // read at most 20 KB
    const reader = request.body.getReader(), dec = new TextDecoder();
    for (;;) { const {done, value} = await reader.read(); if (done) break; text += dec.decode(value, {stream: true}); if (text.length > 20000) { try { await reader.cancel(); } catch (e) {} return fail(413, "too large"); } }
  }
  let body; try { body = JSON.parse(text); } catch (e) { return fail(400, "bad request"); }
  if (!body || typeof body !== "object") return fail(400, "bad request");
  if (action === "unsubscribe") {
    let u; try { u = new URL(String(body.endpoint || "")); } catch (e) { return fail(400, "bad endpoint"); }
    await kv.delete("push:s:" + await sha256(u.href));
    return json({ok: true});
  }
  const sub = cleanSub(body.sub);
  if (!sub) return fail(400, "bad subscription");
  const id = await sha256(sub.endpoint), now = new Date().toISOString();
  const old = JSON.parse(await kv.get("push:s:" + id) || "null");
  if (!old && await hit(kv, `new:push:${net}:${new Date().toISOString().slice(0, 10)}`, 90000, 10)) return fail(429, "too many new devices today");
  // kept for 400 days after the last change; a browser that has not opened the site in that time is let go
  await kv.put("push:s:" + id, JSON.stringify({sub, rules: cleanRules(body.rules), lang: body.lang === "bn" ? "bn" : "en", created: old && old.created || now, updated: now}), {expirationTtl: 400 * 86400});
  return json({ok: true, id: id.slice(0, 12)});
}
