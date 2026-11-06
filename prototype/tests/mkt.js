const {chromium}=require('playwright');const fs=require('fs');
const LIB=fs.readFileSync((d=>[d,require('path').join(d,'dist')].map(x=>require('path').join(x,'lightweight-charts.standalone.production.js')).find(f=>fs.existsSync(f)))(require('path').dirname(require.resolve('lightweight-charts/package.json').replace(/package\.json$/,'dist/lightweight-charts.standalone.production.js'))),'utf8');const html=fs.readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
(async()=>{const b=await chromium.launch();
for(const [w,h] of [[1440,900],[390,844]]){
 const p=await b.newPage({viewport:{width:w,height:h}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=r.request().url();if(u.includes('lightweight-charts'))return r.fulfill({body:LIB,contentType:'application/javascript'});if(u.startsWith('http://proto.local'))return r.fulfill({body:'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+html+'</body></html>',contentType:'text/html'});if(u.startsWith('http'))return r.abort();return r.continue()});
 await p.goto('http://proto.local/#profile');await p.waitForTimeout(300);await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]');
 const navs=()=>p.evaluate(()=>[...document.querySelectorAll('#rail .nav span:first-child')].map(x=>x.textContent).slice(0,8).join('|'));
 const tabs=()=>p.evaluate(()=>[...document.querySelectorAll('#tabbar a span')].map(x=>x.textContent).join('|'));
 const r={start:[await navs(),await tabs()]};
 await p.uncheck('[data-mkt="dse"]');await p.waitForTimeout(150);r.noDse=[await navs(),await tabs()];
 await p.selectOption('#main-mkt','us');await p.waitForTimeout(150);r.mainUs=await tabs();
 await p.uncheck('[data-mkt="fx"]');await p.uncheck('[data-mkt="us"]');await p.waitForTimeout(150);
 await p.click('[data-mkt="crypto"]');await p.waitForTimeout(150);r.lastOne=await p.isChecked('[data-mkt="crypto"]');r.onlyCrypto=[await navs(),await tabs()];
 await p.evaluate(()=>location.hash='home');await p.waitForTimeout(150);r.homeStrip=await p.evaluate(()=>[...document.querySelectorAll('.strip .s')].map(x=>x.textContent).join('|'));
 await p.evaluate(()=>location.hash='calculators');await p.waitForTimeout(150);r.calcTabs=await p.evaluate(()=>[...document.querySelectorAll('#calc2Tabs button')].map(x=>x.textContent).join('|'));
 await p.evaluate(()=>location.hash='profile');await p.waitForTimeout(150);for(const m of ['fx','dse','us'])await p.check(`[data-mkt="${m}"]`);
 await p.evaluate(()=>location.hash='calculators');await p.waitForTimeout(150);await p.click('[data-calctab="us"]');r.us=(await p.textContent('#usOut')).replace(/\s+/g,' ').slice(0,200);
 await p.evaluate(()=>location.hash='us-aapl');await p.waitForTimeout(700);r.usChart=await p.evaluate(()=>!!document.querySelector('.sc-main canvas'));
 await p.screenshot({path:`mkt-${w}.png`});
 await p.evaluate(()=>location.hash='us');await p.waitForTimeout(150);if(w===390)await p.screenshot({path:'mkt-us-390.png'});
 const over=await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
 console.log(w,JSON.stringify(r,null,0),'overflow',over,'errors',JSON.stringify(errs));await p.close()}
await b.close()})();
