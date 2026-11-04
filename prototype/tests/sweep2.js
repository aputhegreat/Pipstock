const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const html=require('fs').readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
const routes=['home','brief','news','markets','crypto','inst-ethusd','us','us-aapl','chart-nvda','inst-xauusd','dse','company-gp','screener','signals','archive','calendar','portfolio','calculator','brokers','journal','learn','methodology','corrections','plans','profile'];
for(const [w,h] of [[390,844],[820,1180],[1180,820],[1920,1080]]){
 const p=await b.newPage({viewport:{width:w,height:h}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
 // third-party widgets (TradingView) run in a sandboxed frame and are not this page's code; keep them off the network so the sweep checks only Pipstock
 await p.route(/tradingview\.com/,r=>r.abort());
 await p.setContent('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+html+'</body></html>',{waitUntil:'domcontentloaded'});
 await p.waitForTimeout(300);await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]');await p.evaluate(()=>document.querySelector('#plan-pro').click());
 const over=[];for(const r of routes){await p.evaluate(r=>location.hash=r,r);await p.waitForTimeout(50);if(await p.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth+1))over.push(r)}
 await p.evaluate(()=>location.hash='signals');await p.waitForTimeout(80);await p.click('.chart-fs');await p.waitForTimeout(80);
 if(w===1920){await p.click('[data-close]');await p.click('#fsBtn');await p.evaluate(()=>location.hash='home');await p.waitForTimeout(100);await p.screenshot({path:'r-1920.png'})}
 else {await p.click('[data-close]');await p.evaluate(()=>location.hash='home');await p.waitForTimeout(300);await p.screenshot({path:`r-${w}.png`})}
 console.log(w,'errors',JSON.stringify(errs),'overflow',JSON.stringify(over));await p.close()}
await b.close()})();
