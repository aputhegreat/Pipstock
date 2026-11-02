/* Health check for an outside monitor (for example a cron-job.org job with failure emails).

   GET /api/health -> 200 when the published data is fresh, 503 when it is more than 4 hours old
   or missing. The engine runs every 2 hours, so 503 means two runs in a row did not arrive.
   It reads health.json, written next to the page by build_live.py at every build. */

const MAX_AGE_H = 4;
const json = (body, status) => new Response(JSON.stringify(body), {
  status, headers: {"content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff"}});

export async function onRequest({request, env}) {
  if (request.method !== "GET" && request.method !== "HEAD") return json({ok: false, error: "use GET"}, 405);
  let h = null;
  try {
    const r = await env.ASSETS.fetch(new Request(new URL("/health.json", request.url)));
    if (r.ok) h = await r.json();
  } catch (e) { h = null; }
  const t = Date.parse(h && h.generated);
  if (!Number.isFinite(t)) return json({ok: false, error: "no data time found"}, 503);
  const age = (Date.now() - t) / 3.6e6;
  const body = {ok: age <= MAX_AGE_H, data_generated: new Date(t).toISOString(), age_hours: Math.round(age * 10) / 10, dse_companies: h.dse_companies || 0};
  if (!body.ok) body.error = `data is ${body.age_hours} hours old (limit ${MAX_AGE_H})`;
  return json(body, body.ok ? 200 : 503);
}
