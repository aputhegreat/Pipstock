const {chromium}=require('playwright');const fs=require('fs');const html=fs.readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
(async()=>{const b=await chromium.launch();
for(const [w,h] of [[1440,1000],[390,844]]){
 const p=await b.newPage({viewport:{width:w,height:h}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local'))return r.fulfill({body:'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+html+'</body></html>',contentType:'text/html'});if(u.startsWith('http'))return r.abort();return r.continue()});
 await p.goto('http://proto.local/#calendar');await p.waitForTimeout(300);await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]');await p.waitForTimeout(100);
 const day=()=>p.evaluate(()=>{const c=document.querySelector('#calDayCard');return c?c.innerText.replace(/\s+/g,' ').slice(0,180):''});
 const r={title:await p.textContent('#calTitle'),today:await day()};
 await p.click('[data-calnav="1"]');r.nov=await p.textContent('#calTitle');await p.click('[data-calday="2026-11-05"]');r.nov5=await day();
 await p.click('[data-calf="us"]');await p.click('[data-calday="2026-11-19"]');r.usNvda=await day();
 await p.click('[data-calf="mine"]');await p.click('[data-calday="2026-11-03"]');r.mineGP=await day();
 await p.click('[data-calf="all"]');await p.click('[data-calview="list"]');r.listCards=await p.$$eval('#calBody .card',x=>x.length);
 await p.click('[data-calview="month"]');await p.click('[data-caltoday]');r.back=await p.textContent('#calTitle');
 if(w===1440)await p.screenshot({path:'cal-1440.png'});
 await p.click('[data-calday="2026-10-29"]');
 if(w===390)await p.screenshot({path:'cal-390.png',fullPage:true});
 const over=await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
 console.log(w,JSON.stringify(r),'overflow',over,'errors',JSON.stringify(errs));await p.close()}
await b.close()})();
