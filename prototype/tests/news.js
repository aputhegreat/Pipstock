const {chromium}=require('playwright');const fs=require('fs');const html=fs.readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
(async()=>{const b=await chromium.launch();
for(const [w,h] of [[1440,900],[390,844]]){
 const p=await b.newPage({viewport:{width:w,height:h}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local'))return r.fulfill({body:'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+html+'</body></html>',contentType:'text/html'});if(u.startsWith('http'))return r.abort();return r.continue()});
 await p.goto('http://proto.local/#news');await p.waitForTimeout(300);await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]');
 const st=()=>p.evaluate(()=>({tabs:[...document.querySelectorAll('#newsTabs button')].map(x=>x.textContent.trim()).join('|'),on:document.querySelector('#newsTabs .on').textContent.trim(),n:document.querySelectorAll('.news-card').length,first:(document.querySelector('.news-card h3')||{}).textContent}));
 const r={start:await st()};
 for(const t of ['fx','crypto','us']){await p.click(`[data-newstab="${t}"]`);r[t]=await st();}
 await p.click('[data-newssort="score"]');r.sorted=(await st()).first;
 await p.check('#news-high');r.high=(await st()).n;await p.uncheck('#news-high');
 if(w===1440)await p.screenshot({path:'news-1440.png'});
 await p.click('#lang-bn');await p.waitForTimeout(100);r.bn=await p.evaluate(()=>document.querySelector('.news-dl dd:nth-of-type(2)').textContent.slice(0,60));
 await p.click('#lang-en');
 await p.evaluate(()=>location.hash='profile');await p.waitForTimeout(100);await p.uncheck('[data-mkt="us"]');await p.evaluate(()=>location.hash='news');await p.waitForTimeout(150);r.noUs=(await st()).tabs;
 const over=await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
 if(w===390)await p.screenshot({path:'news-390.png'});
 console.log(w,JSON.stringify(r),'overflow',over,'errors',JSON.stringify(errs));await p.close()}
await b.close()})();
