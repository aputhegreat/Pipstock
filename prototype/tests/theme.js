const {chromium}=require('playwright');const fs=require('fs');
const LIB=fs.readFileSync((d=>[d,require('path').join(d,'dist')].map(x=>require('path').join(x,'lightweight-charts.standalone.production.js')).find(f=>fs.existsSync(f)))(require('path').dirname(require.resolve('lightweight-charts/package.json').replace(/package\.json$/,'dist/lightweight-charts.standalone.production.js'))),'utf8');const html=fs.readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
(async()=>{const b=await chromium.launch();
for(const [w,h,scheme] of [[1440,900,'light'],[390,844,'dark']]){
 const p=await b.newPage({viewport:{width:w,height:h},colorScheme:scheme});const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=r.request().url();if(u.includes('lightweight-charts'))return r.fulfill({body:LIB,contentType:'application/javascript'});if(u.startsWith('http://proto.local'))return r.fulfill({body:'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+html+'</body></html>',contentType:'text/html'});if(u.startsWith('http'))return r.abort();return r.continue()});
 await p.goto('http://proto.local/');await p.waitForTimeout(300);await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]');
 const bg=()=>p.evaluate(()=>[document.documentElement.getAttribute('data-theme'),getComputedStyle(document.body).backgroundColor]);
 const res={start:await bg()};
 await p.evaluate(()=>location.hash='company-gp');await p.waitForTimeout(600);
 for(const t of ['dark','light','system']){await p.click(`.top [data-themeset="${t}"]`);await p.waitForTimeout(400);res[t]=await bg();}
 await p.click('.top [data-themeset="dark"]');await p.waitForTimeout(500);
 const over=await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
 await p.screenshot({path:`theme-${w}.png`});
 await p.evaluate(()=>location.hash='profile');await p.waitForTimeout(200);await p.click('.content [data-themeset="light"]');res.profileLight=await bg();
 await p.reload();await p.waitForTimeout(400);res.afterReload=await bg();
 console.log(w,scheme,JSON.stringify(res),'overflow',over,'errors',JSON.stringify(errs));await p.close()}
await b.close()})();
