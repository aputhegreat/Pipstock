const {chromium}=require('playwright');const fs=require('fs');const html=fs.readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
(async()=>{const b=await chromium.launch();
for(const [w,h] of [[1440,900],[390,844]]){
 const p=await b.newPage({viewport:{width:w,height:h}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local'))return r.fulfill({body:'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+html+'</body></html>',contentType:'text/html'});if(u.startsWith('http'))return r.abort();return r.continue()});
 await p.goto('http://proto.local/#home');await p.waitForTimeout(300);await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]');
 const rows=()=>p.evaluate(()=>[...document.querySelectorAll('#watchCard tbody tr b')].map(x=>x.textContent).join(','));
 const toast=()=>p.evaluate(()=>{const t=[...document.querySelectorAll('.toast')].pop();return t?t.textContent:''});
 const r={start:await rows()};
 for(const s of ['nvda','ETHUSD','xyz','GP']){await p.fill('#wl-add',s);await p.click('#wlForm button');await p.waitForTimeout(80);r['add_'+s]=[await rows(),await toast()];}
 await p.fill('#wl-add','AAPL');await p.click('#wlForm button');await p.fill('#wl-add','KO');await p.click('#wlForm button');await p.waitForTimeout(80);r.cap=[await rows(),await toast()];
 await p.click('[data-wlalert="NVDA"]');await p.fill('#al-above','150');await p.click('[data-alsave="NVDA"]');r.badAbove=await p.textContent('#al-msg');
 await p.fill('#al-above','200');await p.fill('#al-below','170');await p.click('[data-alsave="NVDA"]');await p.waitForTimeout(80);
 r.alertBtn=await p.textContent('[data-wlalert="NVDA"]');
 await p.click('[data-wlrm="GP"]');await p.waitForTimeout(80);r.afterRm=await rows();
 await p.click('#watchCard tbody tr:first-child td:first-child');await p.waitForTimeout(150);r.nav=await p.evaluate(()=>location.hash);
 await p.evaluate(()=>location.hash='home');await p.waitForTimeout(150);
 const over=await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
 const el=await p.$('#watchCard');await el.screenshot({path:`wl-${w}.png`});
 console.log(w,JSON.stringify(r),'overflow',over,'errors',JSON.stringify(errs));await p.close()}
await b.close()})();
