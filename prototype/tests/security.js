// Security regressions (from the Nov 2026 audit): markup planted in every stored setting, in the
// URL and in a restored backup must never run; backups never carry the sync keys and a backup can
// never sign this device into another account.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
const P=l=>`x"'><img src=x onerror=__x('${l}')>`;
async function page(b){const ctx=await b.newContext();await ctx.addInitScript(()=>{window.__hits=[];window.__x=l=>window.__hits.push(l)});
 const p=await ctx.newPage({viewport:{width:1280,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');return p}
(async()=>{const b=await chromium.launch();
 // 1. every stored setting poisoned, every screen opened
 const seed=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures','xss-seed.json'),'utf8'));
 const p=await page(b);await p.evaluate(s=>{localStorage.clear();for(const [k,v] of Object.entries(s))localStorage.setItem(k,JSON.stringify(v));localStorage.setItem('ps_consent','false')},seed);await p.reload();await p.waitForTimeout(500);
 const routes=await p.evaluate(()=>Object.keys(V));
 for(const r of [...routes,'company-gp','us-aapl','inst-xauusd','compare-GP,BATBC']){await p.evaluate(h=>location.hash=h,r);await p.waitForTimeout(r.startsWith('company')?400:120)}
 let hits=await p.evaluate(()=>window.__hits);check(!hits.length,'stored settings ran code: '+[...new Set(hits)].slice(0,8));
 // 2. markup in the URL
 const q=await page(b);await q.evaluate(()=>localStorage.setItem('ps_consent','false'));await q.reload();await q.waitForTimeout(300);
 for(const pre of ['inst-','company-','us-','chart-','compare-','lesson-','']){await q.evaluate(h=>location.hash=h,pre+P('hash:'+pre));await q.waitForTimeout(250)}
 hits=await q.evaluate(()=>window.__hits);check(!hits.length,'URL ran code: '+hits);
 // 3. backups: never carry the sync keys; a crafted one can neither run code nor switch the account
 const r=await page(b);await r.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_sync',JSON.stringify({user:'victim',ek:'E'.repeat(44),ak:'a'.repeat(64)}))});await r.reload();await r.waitForTimeout(300);
 const bk=await r.evaluate(()=>bkCollect());check(!('ps_sync' in bk)&&!('ps_syncmeta' in bk)&&!('ps_plan' in bk),'backup carries device keys: '+Object.keys(bk));
 const res=await r.evaluate(async pay=>{const evil={app:'pipstock',v:1,data:{ps_tx:JSON.stringify({salary:pay}),ps_sync:JSON.stringify({user:'attacker',ek:'X'.repeat(44),ak:'b'.repeat(64)}),ps_plan:'"premium"',ps_watch:'["GP"]'}};
  const o=await bkOpen(JSON.stringify(evil));BK_PENDING=o;setTimeout(bkApply,50);return {keys:Object.keys(o.data)}},P('bk.tx'));
 await r.waitForTimeout(1200);await r.waitForLoadState('load');await r.evaluate(()=>{location.hash='tax'});await r.waitForTimeout(400);
 const after=await r.evaluate(()=>({sync:JSON.parse(localStorage.getItem('ps_sync')||'null'),plan:localStorage.getItem('ps_plan'),hits:window.__hits}));
 check(after.sync&&after.sync.user==='victim','a backup switched the sync account: '+JSON.stringify(after.sync));check(after.plan!=='"premium"','a backup changed the plan');check(!after.hits.length,'restored backup ran code: '+after.hits);
 check(!res.keys.includes('ps_sync')&&!res.keys.includes('ps_plan'),'backup reader kept device keys');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
