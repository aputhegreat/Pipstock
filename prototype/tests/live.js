// Page built by build_live.py: every screen renders without errors, live values replace samples,
// the chart uses real candles, and news cards link to the publisher.
// Run: python3 prototype/build_live.py engine/output /tmp/live.html && LIVE_HTML=/tmp/live.html node tests/live.js
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const html=fs.readFileSync(process.env.LIVE_HTML||path.join(__dirname,'..','live','index.html'),'utf8');
const lwd=path.dirname(require.resolve('lightweight-charts/package.json').replace(/package\.json$/,'dist/lightweight-charts.standalone.production.js'));const lw=[path.join(lwd,'lightweight-charts.standalone.production.js'),path.join(lwd,'dist','lightweight-charts.standalone.production.js')].find(f=>fs.existsSync(f));
const routes=['home','brief','news','markets','crypto','inst-xauusd','inst-btcusd','inst-eurusd','dse','us','us-aapl','signals','archive','calendar','portfolio','calculators','calculator','profile'];
(async()=>{const b=await chromium.launch();
 for(const w of [1440,390,360]){const p=await b.newPage({viewport:{width:w,height:900}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
  await p.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local')){const pth=decodeURIComponent(new URL(u).pathname);if(pth.startsWith('/dse/')){const fp=path.join(path.dirname(process.env.LIVE_HTML||path.join(__dirname,'..','live','index.html')),pth);return fs.existsSync(fp)?r.fulfill({body:fs.readFileSync(fp),contentType:'application/json'}):r.fulfill({status:404,body:''})}return r.fulfill({body:html,contentType:'text/html; charset=utf-8'})}
   if(u.includes('lightweight-charts'))return r.fulfill({body:fs.readFileSync(lw),contentType:'application/javascript'});return r.abort()});
  await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_plan','"premium"')});await p.reload();await p.waitForTimeout(500);
  const over=[];for(const r of routes){await p.evaluate(r=>location.hash=r,r);await p.waitForTimeout(250);
   if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))over.push(r);
   if(['home','news','inst-xauusd','brief','calendar'].includes(r))await p.screenshot({path:`live-${r}-${w}.png`})}
  await p.evaluate(()=>location.hash='inst-xauusd');await p.waitForTimeout(500);
  const out=await p.evaluate(()=>({asof:ASOF,gold:[INSTR.xauusd.price,INSTR.xauusd.src,INSTR.xauusd.time],
   badge:document.querySelector('.pagehead .sample')?.textContent,news:NEWS_DATA.length,links:NEWS_DATA.filter(x=>/^https:/.test(x.link)).length,
   cal:CAL.filter(e=>e.m==='eco').length,signals:SIGNALS.map(s=>s.id),aapl:US.AAPL.price,today:TODAY}));
  await p.evaluate(()=>location.hash='news');await p.waitForTimeout(300);
  const [pop]=await Promise.all([p.waitForEvent('popup',{timeout:3000}).catch(()=>null),p.click('[data-newsopen]')]);
  out.popup=pop?pop.url().slice(0,60):null;
  console.log(w,JSON.stringify(out),'overflow',over,'errors',errs);await p.close()}
 await b.close()})();
