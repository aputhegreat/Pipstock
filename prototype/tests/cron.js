// Engine timer link (functions/api/cron): starts the engine workflow on GitHub with the right
// headers, at most once in 100 minutes, never shows the token, and says clearly what is wrong.
const fs=require('fs'),path=require('path'),os=require('os');const fail=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
class KV{constructor(){this.m=new Map()}async get(k){const v=this.m.get(k);return v?v:null}async put(k,v){this.m.set(k,String(v))}async delete(k){this.m.delete(k)}}
(async()=>{const tmp=path.join(os.tmpdir(),'pipstock-cron-fn.mjs');fs.writeFileSync(tmp,fs.readFileSync(path.join(__dirname,'..','functions','api','cron','[job].js'),'utf8'));
 const {onRequest}=await import(tmp);const kv=new KV();const calls=[];let gh=204;
 globalThis.fetch=async(url,o)=>{calls.push({url,o});return new Response(null,{status:gh})};
 const call=async(job='engine',env={SYNC:kv,ENGINE_DISPATCH_TOKEN:'github_pat_TEST'})=>{const r=await onRequest({request:new Request('https://x/api/cron/'+job),env,params:{job}});return {s:r.status,t:await r.text()}};
 let r=await call('engine',{SYNC:kv});check(r.s===503,'no token: not set up');
 r=await call('other');check(r.s===404,'unknown job');
 r=await call();const c=calls[0];
 check(r.s===200&&JSON.parse(r.t).started===true,'starts the engine: '+r.t);
 check(c&&c.url==='https://api.github.com/repos/aputhegreat/Pipstock/actions/workflows/pipstock-engine.yml/dispatches'&&c.o.method==='POST','GitHub address');
 const h=c?c.o.headers:{};check(h['Authorization']==='Bearer github_pat_TEST'&&h['Accept']==='application/vnd.github+json'&&h['Content-Type']==='application/json'&&h['User-Agent']&&c.o.body==='{"ref":"main"}','headers and body');
 r=await call();check(r.s===200&&JSON.parse(r.t).started===false&&calls.length===1,'second call within 100 minutes does nothing');
 kv.m.set('cron:engine:last',String(Math.floor(Date.now()/1000)-101*60));gh=401;r=await call();
 check(r.s===502&&/token is wrong/.test(r.t)&&!r.t.includes('github_pat_TEST')&&!kv.m.has('cron:engine:last'),'bad token reported, token not shown, can retry: '+r.t);
 gh=204;r=await call();check(JSON.parse(r.t).started===true,'retry after a failure');
 // with CRON_KEY set the link needs the key
 kv.m.delete('cron:engine:last');const n0=calls.length;
 r=await call('engine',{SYNC:kv,ENGINE_DISPATCH_TOKEN:'github_pat_TEST',CRON_KEY:'s3cret-key-123'});check(r.s===403&&calls.length===n0,'key required');
 const r2=await onRequest({request:new Request('https://x/api/cron/engine?k=s3cret-key-123'),env:{SYNC:kv,ENGINE_DISPATCH_TOKEN:'github_pat_TEST',CRON_KEY:'s3cret-key-123'},params:{job:'engine'}});check(r2.status===200&&calls.length===n0+1,'right key starts the engine');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(fail));process.exit(fail.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
