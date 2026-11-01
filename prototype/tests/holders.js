// Who is buying: rows compare the same two months, changes match the numbers, tabs, phone width.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(200);return p}
const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(300)};
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};await go(p,'holders');
 for(const k of ['f','i','s']){await p.click(`[data-holdtab="${k}"]`);await p.waitForTimeout(150);
  const r=await p.evaluate(k=>{const x=holdRows(k);return {n:x.rows.length,same:x.rows.every(r=>r.h.d===x.latest),math:x.rows.every(r=>Math.abs(r.dp-(r.b-r.a))<1e-9)}},k);out[k]=r;
  check(r.same,'rows compare different months: '+k);check(r.math,'change maths: '+k)}
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save()},l);await go(ph,'holders');await ph.evaluate(()=>render(true));await ph.waitForTimeout(150);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
