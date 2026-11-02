// Web push: the real server code (functions/api/push) with an in-memory KV. Key made once and usable
// by the Python sender; bad subscriptions and rules refused; the page turns push on, sends the
// alert rules, updates them when alerts change, and turns off. The browser's push service is
// stubbed (no network here); everything else is real.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');const os=require('os');const {execFileSync}=require('child_process');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
class KV{constructor(){this.m=new Map()}async get(k){const v=this.m.get(k);return v&&(!v.e||v.e>Date.now())?v.v:null}async put(k,v,o){this.m.set(k,{v:String(v),e:o&&o.expirationTtl?Date.now()+o.expirationTtl*1000:0})}async delete(k){this.m.delete(k)}}
const P256='BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4',AUTH='BTBZMqHH6r4Tts7J_aSIgg';
(async()=>{const src=fs.readFileSync(path.join(__dirname,'..','functions','api','push','[action].js'),'utf8');const tmp=path.join(os.tmpdir(),'pipstock-push-fn.mjs');fs.writeFileSync(tmp,src);
 const {onRequest}=await import(tmp);const kv=new KV();let ipN=0;
 const call=async(action,body,ip)=>{const r=await onRequest({request:new Request('http://localhost/api/push/'+action,{method:body?'POST':'GET',headers:{'content-type':'application/json','cf-connecting-ip':ip||'1.1.1.'+(ipN++%250)},body:body?JSON.stringify(body):undefined}),env:{SYNC:kv},params:{action}});return {status:r.status,j:await r.json()}};
 const k1=await call('key'),k2=await call('key');check(k1.j.ok&&/^[A-Za-z0-9_-]{87}$/.test(k1.j.key)&&k1.j.key===k2.j.key,'one VAPID key: '+JSON.stringify(k1.j));
 check(!JSON.stringify(k1.j).includes(JSON.parse(await kv.get('push:vapid')).d),'private key never sent');
 // the Python sender derives the same public key from the stored private half
 try{const v=JSON.parse(await kv.get('push:vapid'));const py=execFileSync('python3',['-c',"import sys;sys.path.insert(0,'../engine');from pipstock import webpush as w;print(w.b64u(w._raw_pub(w.vapid_private(sys.argv[1]).public_key())))",v.d],{cwd:path.join(__dirname,'..')}).toString().trim();check(py===v.pub,'Python reads the key')}
 catch(e){if(!/No module named 'cryptography'/.test(String(e.stderr||e.message)))fail.push('python key check: '+String(e.message).slice(0,200))}
 const good={endpoint:'https://fcm.googleapis.com/fcm/send/abc',keys:{p256dh:P256,auth:AUTH}};
 check((await call('subscribe',{sub:{...good,endpoint:'https://evil.example/x'},rules:[]})).status===400,'only real push services');
 check((await call('subscribe',{sub:{...good,endpoint:'http://fcm.googleapis.com/x'},rules:[]})).status===400,'https only');
 check((await call('subscribe',{sub:{...good,keys:{p256dh:'x',auth:AUTH}},rules:[]})).status===400,'bad keys');
 check((await call('subscribe',{sub:{...good,endpoint:'https://fcm.googleapis.com:8443/x'},rules:[]})).status===400,'other ports refused');
 const s=await call('subscribe',{sub:good,rules:[{sym:'gp',above:250},{sym:'<b>',above:1},{sym:'X'},{sym:'XAUUSD',move:99},...Array.from({length:80},(_,i)=>({sym:'S'+i,news:true}))],lang:'bn'});
 const rec=JSON.parse(await kv.get([...kv.m.keys()].find(k=>k.startsWith('push:s:'))));
 check(s.j.ok&&rec.rules[0].sym==='GP'&&rec.rules[0].above===250&&rec.rules.length===50&&!rec.rules.some(r=>r.sym==='X'||r.sym==='<B>')&&rec.lang==='bn','rules cleaned: '+JSON.stringify(rec.rules.slice(0,3)));
 check(!('ip' in rec)&&Object.keys(rec).sort().join()==='created,lang,rules,sub,updated','nothing else stored');
 check((await call('unsubscribe',{endpoint:good.endpoint})).j.ok&&![...kv.m.keys()].some(k=>k.startsWith('push:s:')),'unsubscribe');
 for(let i=0;i<31;i++)await call('key',null,'7.7.7.7');check((await call('key',null,'7.7.7.7')).status===429,'rate limit');
 // the page
 const b=await chromium.launch();const ctx=await b.newContext();
 const p=await ctx.newPage({viewport:{width:1280,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.addInitScript(([P256,AUTH])=>{let sub=null;const mk=()=>({endpoint:'https://fcm.googleapis.com/fcm/send/test-device',toJSON(){return {endpoint:this.endpoint,expirationTime:null,keys:{p256dh:P256,auth:AUTH}}},unsubscribe:async()=>{sub=null;return true}});
  if(window.PushManager){PushManager.prototype.getSubscription=async function(){return sub};PushManager.prototype.subscribe=async function(o){if(!(o.applicationServerKey instanceof Uint8Array)||o.applicationServerKey.length!==65)throw new Error('bad key');sub=mk();return sub}}},[P256,AUTH]);
 // a real little server: a service worker script cannot come from Playwright's request routing
 const http=require('http');const srv=http.createServer(async(req,res)=>{const u=new URL(req.url,'http://localhost');
  if(u.pathname.startsWith('/api/push/')){const action=u.pathname.split('/').pop();let body='';for await(const c of req)body+=c;const r=await onRequest({request:new Request(u.href,{method:req.method,headers:{'content-type':'application/json','cf-connecting-ip':'5.5.5.'+(ipN++%200)},body:req.method==='POST'?body:undefined}),env:{SYNC:kv},params:{action}});res.writeHead(r.status,{'content-type':'application/json'});return res.end(await r.text())}
  const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);if(!file.startsWith(root)||!fs.existsSync(file)||fs.statSync(file).isDirectory()){res.writeHead(404);return res.end()}
  res.writeHead(200,{'content-type':f.endsWith('.json')||f.endsWith('.webmanifest')?'application/json':f.endsWith('.js')?'text/javascript':f.endsWith('.png')?'image/png':'text/html; charset=utf-8'});res.end(fs.readFileSync(file))});
 await new Promise(r=>srv.listen(0,'127.0.0.1',r));const base='http://localhost:'+srv.address().port;
 await ctx.grantPermissions(['notifications'],{origin:base});
 await p.goto(base+'/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_alerts',JSON.stringify({GP:{above:250}}))});await p.reload();
 p.on('console',m=>{if(m.type()==='warning'||m.type()==='error')console.log('console:',m.text().slice(0,200))});const reg=await p.evaluate(()=>Promise.race([navigator.serviceWorker.ready.then(()=>'ready'),new Promise(r=>setTimeout(()=>r('no sw: '+canSW()+' '+isSecureContext),8000))]));check(reg==='ready','service worker: '+reg);await p.evaluate(()=>{location.hash='alerts'});await p.waitForTimeout(500);
 check(await p.$('[data-push="on"]'),'turn-on button');await p.click('[data-push="on"]');await p.waitForTimeout(800);
 const subs=()=>[...kv.m.keys()].filter(k=>k.startsWith('push:s:'));
 check(subs().length===1&&JSON.parse(await kv.get(subs()[0])).rules[0].sym==='GP','subscribed with the rules');check(await p.$('[data-push="off"]'),'shows on');
 await p.evaluate(()=>{S.alerts.BATBC={move:3};save()});await p.waitForTimeout(3200);
 check(subs().length===1&&JSON.parse(await kv.get(subs()[0])).rules.some(r=>r.sym==='BATBC'&&r.move===3),'rules updated after a change');
 await p.click('[data-push="off"]');await p.waitForTimeout(600);check(subs().length===0&&await p.$('[data-push="on"]'),'turned off');
 // the service worker shows what arrives and opens only Pipstock pages
 const sw=fs.readFileSync(path.join(__dirname,'..','pwa','sw.js'),'utf8');check(/addEventListener\('push'/.test(sw)&&/notificationclick/.test(sw)&&/\^#\[\\w-\]\{0,40\}\$/.test(sw),'service worker handles push');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();srv.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
