// Zakat calculator: nisab from the BAJUS gold and silver price, 2.5% above the nisab, nothing below it,
// debts deducted, gold basis, both languages at phone width.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.removeItem('ps_zk')});await p.reload();await p.waitForTimeout(200);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 const pr=await p.evaluate(()=>zkPrices());out.pr=pr;check(pr.g22>100000&&pr.s22>1000,'gold and silver prices present');
 await p.evaluate(()=>{location.hash='zakat'});await p.waitForTimeout(300);
 const ids=['cash','bank','savings','gold22','gold21','gold18','goldTr','silver','shares','funds','business','receivable','other','debts'];
 for(const k of ids)await p.fill('#zk-'+k,'0');
 const txt=async()=>(await p.innerText('#zkOut')).replace(/\s+/g,' ');
 const tk=n=>Math.round(n).toLocaleString('en-US');
 // below the silver nisab
 await p.fill('#zk-cash','100000');await p.waitForTimeout(150);let t=await txt();check(/no zakat/i.test(t),'below nisab: no zakat');check(t.includes(tk(52.5*pr.s22-100000)),'shortfall shown: '+t.slice(0,200));
 // above: 300,000 cash + 2 bhori 22K gold - 50,000 debts
 await p.fill('#zk-cash','300000');await p.fill('#zk-gold22','2');await p.fill('#zk-debts','50000');await p.waitForTimeout(150);t=await txt();
 const net=300000+2*pr.g22-50000;out.net=net;check(t.includes(tk(net)),'net wealth');check(t.includes(tk(net*0.025)),'2.5% due: '+tk(net*0.025));
 // gold basis: same wealth is under 7.5 bhori of gold
 await p.selectOption('#zk-basis','gold');await p.waitForTimeout(150);t=await txt();
 if(net<7.5*pr.g22)check(/no zakat/i.test(t)&&t.includes(tk(7.5*pr.g22)),'gold nisab applies');
 check(await p.evaluate(()=>JSON.parse(localStorage.getItem('ps_zk')||'{}').basis)==='gold','saved');
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save();location.hash='zakat'},l);await ph.waitForTimeout(150);await ph.evaluate(()=>render(true));await ph.waitForTimeout(200);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l);if(!await ph.$('#zkOut .zk-result'))fail.push('no result: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
