// Net worth: totals with the live portfolio and gold by weight, debts, monthly history kept per month,
// removing items, bad values, both languages at phone width.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.removeItem('ps_nw')});await p.reload();await p.waitForTimeout(200);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 await p.evaluate(()=>{location.hash='networth'});await p.waitForTimeout(300);
 const add=async(k,c,n,v)=>{await p.selectOption('#nw-k',k);await p.selectOption('#nw-cat',c);await p.fill('#nw-n',n);await p.fill('#nw-v',String(v));await p.click('[data-nwadd]');await p.waitForTimeout(80)};
 await add('asset','cash','City Bank',250000);await add('asset','gold','',3);await add('debt','car','',400000);
 const r=await p.evaluate(()=>({pf:pfMarketValue(),g:zkPrices().g22,t:nwTotals(),nw:JSON.parse(localStorage.getItem('ps_nw'))}));out.r={pf:r.pf,g:r.g,t:r.t};
 const want=r.pf+250000+3*r.g-400000;check(Math.abs(r.t.net-want)<1,'net worth: '+r.t.net+' vs '+want);
 const net=await p.innerText('#nwNet');check(net.replace(/[^\d]/g,'')===String(Math.round(want)),'net on the page: '+net);
 check(r.nw.items.length===3&&r.nw.snaps.length===1&&r.nw.snaps[0].a-r.nw.snaps[0].l===Math.round(want),'saved with this month');
 // editing a value updates totals; empty or negative counts as 0
 await p.fill('[data-nwv]:nth-of-type(1)','-5');await p.waitForTimeout(100);check((await p.evaluate(()=>NW.items[0].v))===0,'negative value counted as 0');
 await p.fill('[data-nwv]','300000');await p.waitForTimeout(100);check(Math.abs((await p.evaluate(()=>nwTotals().net))-(want+50000))<1,'edited value');
 // excluding the portfolio
 await p.uncheck('#nw-pf');await p.waitForTimeout(100);check(Math.abs((await p.evaluate(()=>nwTotals().net))-(want+50000-r.pf))<1,'portfolio excluded');
 // an earlier month stays; this month is replaced, not duplicated
 await p.evaluate(()=>{NW.snaps.unshift({m:'2026-09',a:900000,l:100000});nwSave();nwInit()});await p.waitForTimeout(150);
 const sn=await p.evaluate(()=>NW.snaps);check(sn.length===2&&sn[0].m==='2026-09','history keeps earlier months: '+JSON.stringify(sn));
 check(await p.$$eval('#nwHist rect',x=>x.length)===2&&await p.$$eval('#nwHist tbody tr',x=>x.length)===2,'chart and table');
 // remove; a bad stored value is cleaned on load
 await p.click('[data-nwdel]');await p.waitForTimeout(100);check((await p.evaluate(()=>NW.items.length))===2,'removed');
 await p.evaluate(()=>{localStorage.setItem('ps_nw',JSON.stringify({items:[{k:'asset',cat:'cash',v:'abc'},{k:'x',cat:'cash',v:1},{k:'asset',cat:'cash',n:'<img src=x onerror=alert(1)>',v:5}],snaps:[{m:'bad'}]}));nwInit()});await p.waitForTimeout(150);
 const c=await p.evaluate(()=>({n:NW.items.length,v:NW.items[0].v,img:!!document.querySelector('#nwList img')}));check(c.n===2&&c.v===0&&!c.img,'stored data cleaned: '+JSON.stringify(c));
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save();localStorage.setItem('ps_nw',JSON.stringify({items:[{id:'a',k:'asset',cat:'property',n:'Flat in Mirpur',v:9500000},{id:'b',k:'debt',cat:'home',v:4000000}]}));location.hash='networth'},l);await ph.waitForTimeout(150);await ph.evaluate(()=>render(true));await ph.waitForTimeout(250);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l);if(!await ph.$('#nwNet'))fail.push('no total: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
