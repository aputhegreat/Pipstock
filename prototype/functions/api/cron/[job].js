/* Start the engine on a timer (Cloudflare Pages Function, KV binding "SYNC").

   GET /api/cron/engine -> starts the pipstock-engine workflow on GitHub, at most once every
   100 minutes however often it is called. A timer service (cron-job.org) opens this plain link
   every 2 hours, so it needs no headers, body or token of its own.

   The GitHub token (permission: Actions read and write on this repository only) is the Pages
   secret ENGINE_DISPATCH_TOKEN, added by the owner in the Cloudflare dashboard. It is never sent
   to the caller, and errors never include it. If the Pages secret CRON_KEY is also set, the link
   must carry it: /api/cron/engine?k=<CRON_KEY>. */

const REPO = "aputhegreat/Pipstock";
const WORKFLOW = "pipstock-engine.yml";
const MIN_GAP_S = 100 * 60;
const RETRY_S = 10 * 60;   // after a failed start, the next try waits this long (one KV write per failure, not per call)

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: {"content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff"}});

export async function onRequest(context) {
  const {request, env, params} = context;
  if (String(params.job || "") !== "engine") return json({ok: false, error: "unknown job"}, 404);
  if (request.method !== "GET" && request.method !== "POST") return json({ok: false, error: "use GET"}, 405);
  const token = String(env.ENGINE_DISPATCH_TOKEN || "").trim();
  if (!token || !env.SYNC) return json({ok: false, error: "not set up on this site yet"}, 503);
  const want = String(env.CRON_KEY || "");
  if (want) {   // compared in constant time
    const got = new URL(request.url).searchParams.get("k") || "";
    let d = got.length ^ want.length;
    for (let i = 0; i < want.length; i++) d |= want.charCodeAt(i) ^ (got.charCodeAt(i) || 0);
    if (d) return json({ok: false, error: "wrong or missing key"}, 403);
  }
  const kv = env.SYNC, now = Math.floor(Date.now() / 1000);
  const last = parseInt(await kv.get("cron:engine:last") || "0", 10);
  if (now - last < MIN_GAP_S) return json({ok: true, started: false, reason: "started recently", next_after: new Date((last + MIN_GAP_S) * 1000).toISOString()});
  await kv.put("cron:engine:last", String(now), {expirationTtl: 86400});   // taken before the call, so two calls at once start one run
  let r;
  try {
    r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
      method: "POST",
      headers: {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json", "User-Agent": "pipstock-cron"},
      body: JSON.stringify({ref: "main"})});
  } catch (e) {
    await kv.put("cron:engine:last", String(now - MIN_GAP_S + RETRY_S), {expirationTtl: 86400});
    return json({ok: false, error: "GitHub could not be reached"}, 502);
  }
  if (r.status === 204) return json({ok: true, started: true, at: new Date(now * 1000).toISOString()});
  await kv.put("cron:engine:last", String(now - MIN_GAP_S + RETRY_S), {expirationTtl: 86400});   // try again in 10 minutes
  if (!want) return json({ok: false, error: "the engine could not be started; try again later"}, 502);   // details only for a caller with the key
  const hint = r.status === 401 ? "the GitHub token is wrong or has expired"
    : r.status === 403 || r.status === 404 ? "the GitHub token needs Actions: Read and write on Pipstock"
    : "GitHub refused the request";
  return json({ok: false, error: hint, github_status: r.status}, 502);
}
