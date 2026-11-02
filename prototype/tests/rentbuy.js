// Rent or buy, and the Money tools hub: EMI and loan balance, flat value growth, the same money spent
// on both paths, the buying-costs warning, the hub links, and the reorganised sidebar.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.removeItem('ps_rb')});await p.reload();await p.waitForTimeout(200);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 const r=await p.evaluate(()=>{
  const o={price:8e6,down:30,rate:12,years:20,costs:8,rent:30000,rentUp:0,service:0,growth:0,ret:0,horizon:20};const a=rbRun(o);
  // with no growth, no return and no rent rise: buyer owns the flat (8M) after 20 years plus saved nothing (EMI > rent);
  // renter has the down payment + costs + every month (EMI - rent)
  const want=8e6*0.38+(a.emi-30000)*240;
  const g=rbRun({...o,growth:5,horizon:10}),i=rbRun({...o,ret:7,horizon:10}),z=rbRun({...o,ret:7,horizon:10,rent:0});
  return {emi:a.emi,buy:a.buy,rent:a.rentW,want,bal:a.bal,home:g.home,iRent:i.rentW,zBuy:z.buy,zRent:z.rentW}});
 out.r=r;check(Math.abs(r.emi-emiOfNode(5.6e6,12,240))<0.01,'EMI');check(r.bal<1&&Math.abs(r.buy-8e6)<1,'loan paid off, flat owned: '+r.buy);
 check(Math.abs(r.rent-r.want)<1,'renter invests the difference: '+r.rent+' vs '+r.want);check(Math.abs(r.home-8e6*Math.pow(1.05,10))<1,'flat value growth');
 await p.evaluate(()=>{location.hash='rentbuy'});await p.waitForTimeout(300);await p.fill('#rb-costs','0');await p.waitForTimeout(150);
 check(/Buying costs are set to 0/.test(await p.innerText('#rbOut')),'buying costs warning');await p.fill('#rb-costs','8');await p.waitForTimeout(150);
 check(!/Buying costs are set to 0/.test(await p.innerText('#rbOut'))&&/comes out ahead by/.test(await p.innerText('#rbOut')),'verdict');
 // hub and sidebar
 await p.evaluate(()=>{location.hash='tools'});await p.waitForTimeout(300);
 const hub=await p.$$eval('.tool-card',a=>a.map(x=>x.getAttribute('href')));out.hub=hub;
 for(const h of ['#savings','#dps','#goal','#dividends','#networth','#loan','#rentbuy','#tax','#zakat','#calculators','#calculator','#paper','#brokers'])check(hub.includes(h),'hub has '+h);
 const rail=await p.$$eval('#rail a.nav',a=>a.map(x=>x.getAttribute('href')));check(!rail.includes('#rentbuy')&&!rail.includes('#goal')&&rail.includes('#tools')&&rail.includes('#zakat'),'sidebar shows the main tools only');
 const grp=await p.$$eval('#rail .navgrp .lbl',a=>a.map(x=>x.textContent));check(grp.includes('My investments')&&grp.includes('Money tools'),'groups: '+grp);
 await p.evaluate(()=>{location.hash='rentbuy'});await p.waitForTimeout(250);check(await p.$eval('#rail a.nav.on',a=>a.getAttribute('href'))==='#tools','All tools is lit on a hub-only page');
 for(const h of hub){await p.evaluate(h=>{location.hash=h.slice(1)},h);await p.waitForTimeout(200);if(/Page not found|পেজ পাওয়া যায়নি/.test(await p.innerText('main')))fail.push('broken link '+h)}
 const ph=await page(b,360);for(const l of ['en','bn'])for(const rt of ['rentbuy','tools']){await ph.evaluate(([l,rt])=>{S.lang=l;save();location.hash=rt},[l,rt]);await ph.waitForTimeout(150);await ph.evaluate(()=>render(true));await ph.waitForTimeout(200);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l+' '+rt)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
function emiOfNode(P,y,n){const r=y/1200;return P*r*Math.pow(1+r,n)/(Math.pow(1+r,n)-1)}
