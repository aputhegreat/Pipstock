// Health link for the outside monitor: 200 when data is fresh, 503 when stale or missing.
const fs=require('fs'),path=require('path'),os=require('os');const fail=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
(async()=>{const tmp=path.join(os.tmpdir(),'pipstock-health-fn.mjs');fs.writeFileSync(tmp,fs.readFileSync(path.join(__dirname,'..','functions','api','health.js'),'utf8'));
 const {onRequest}=await import(tmp);let file=null;
 const env={ASSETS:{fetch:async req=>{check(new URL(req.url).pathname==='/health.json','reads health.json');return file?new Response(JSON.stringify(file),{status:200}):new Response('',{status:404})}}};
 const call=async()=>{const r=await onRequest({request:new Request('https://x/api/health'),env});return {s:r.status,j:await r.json()}};
 file={generated:new Date(Date.now()-3600e3).toISOString(),dse_companies:394};let r=await call();check(r.s===200&&r.j.ok&&r.j.age_hours===1&&r.j.dse_companies===394,'fresh: '+JSON.stringify(r));
 file={generated:new Date(Date.now()-5*3600e3).toISOString()};r=await call();check(r.s===503&&/5 hours old/.test(r.j.error),'stale: '+JSON.stringify(r));
 file=null;r=await call();check(r.s===503,'missing');file={generated:'nonsense'};r=await call();check(r.s===503,'bad time');
 const built=path.join(__dirname,'..','live','health.json');if(fs.existsSync(built)){const h=JSON.parse(fs.readFileSync(built,'utf8'));check(Number.isFinite(Date.parse(h.generated)),'build writes health.json')}
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(fail));process.exit(fail.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
