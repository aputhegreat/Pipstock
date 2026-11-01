// Mutual funds: one row per fund with NAV, price-vs-NAV matches the numbers, stale NAVs last
// and marked, sorting, phone width.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))errs.push(m.text())});
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(200);return p}
const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(300)};
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};await go(p,'funds');
 const r=await p.evaluate(()=>{const rows=fundRows();return {n:rows.length,trs:document.querySelectorAll('#view tbody tr').length,math:rows.every(x=>Math.abs(x.disc-(x.o.price/x.nav-1)*100)<1e-9),
  order:[...document.querySelectorAll('#view tbody tr')].map(tr=>!!tr.querySelector('.b-warn')&&/days old|দিন পুরনো/.test(tr.innerText)),stale:rows.filter(x=>x.stale).length}});out.funds=r;
 check(r.trs===r.n,'one row per fund');check(r.math,'price vs NAV');
 if(r.n){const firstStale=r.order.indexOf(true);check(firstStale===-1||r.order.slice(firstStale).every(Boolean),'stale funds not last');check(r.order.filter(Boolean).length===r.stale,'stale marks')}
 if(r.n){await p.click('[data-fdsort="c"]');await p.waitForTimeout(150);const codes=await p.$$eval('#view tbody tr b.mono',x=>x.map(e=>e.textContent));const fresh=await p.evaluate(()=>fundRows().filter(x=>!x.stale).length);
  const f=codes.slice(0,fresh);check(f.join()===[...f].sort().join(),'sort by name')}
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save()},l);await go(ph,'funds');await ph.evaluate(()=>render(true));await ph.waitForTimeout(150);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
