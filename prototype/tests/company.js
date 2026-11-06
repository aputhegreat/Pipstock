// DSE company page built from live engine data: all ten sections render, the chart uses real candles,
// Premium sections lock on the free plan, section buttons scroll, peers link to other companies.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const html=fs.readFileSync(process.env.LIVE_HTML||path.join(__dirname,'..','live','index.html'),'utf8');const lwd=path.dirname(require.resolve('lightweight-charts/package.json').replace(/package\.json$/,'dist/lightweight-charts.standalone.production.js'));const lw=[path.join(lwd,'lightweight-charts.standalone.production.js'),path.join(lwd,'dist','lightweight-charts.standalone.production.js')].find(f=>fs.existsSync(f));
(async()=>{const b=await chromium.launch();
for(const [w,plan,lang] of [[1440,'premium','en'],[390,'premium','bn'],[1440,'free','en']]){const p=await b.newPage({viewport:{width:w,height:900}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local')){const pth=decodeURIComponent(new URL(u).pathname);if((pth.startsWith('/dse/')||/^\/(data|candles|health)\.json$/.test(pth))){const fp=path.join(path.dirname(process.env.LIVE_HTML||path.join(__dirname,'..','live','index.html')),pth);return fs.existsSync(fp)?r.fulfill({body:fs.readFileSync(fp),contentType:'application/json'}):r.fulfill({status:404,body:''})}return r.fulfill({body:html,contentType:'text/html; charset=utf-8'})}if(u.includes('lightweight-charts'))return r.fulfill({body:fs.readFileSync(lw),contentType:'application/javascript'});return r.abort()});
await p.goto('http://proto.local/');await p.evaluate(([pl,lg])=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_plan',JSON.stringify(pl));localStorage.setItem('ps_lang',JSON.stringify(lg))},[plan,lang]);await p.reload();await p.waitForTimeout(300);
await p.evaluate(()=>location.hash='company-gp');await p.waitForTimeout(1200);
const r=await p.evaluate(()=>({sections:[...document.querySelectorAll('section.card h2')].map(h=>h.textContent.slice(0,30)),over:document.documentElement.scrollWidth>innerWidth+1,chart:!!document.querySelector('.sc-host canvas'),locked:!!document.querySelector('.lock')}));
await p.screenshot({path:`company-${w}-${plan}-${lang}.png`,fullPage:true});
await p.click('[data-jump="cf-share"]');await p.waitForTimeout(600);r.jumpY=await p.evaluate(()=>Math.round(document.getElementById('cf-share').getBoundingClientRect().top));
await p.evaluate(()=>location.hash='company-robi');await p.waitForTimeout(300);r.robi=await p.evaluate(()=>document.querySelector('h1').textContent);
console.log(w,plan,lang,JSON.stringify(r),'errors',errs);await p.close()}
await b.close()})();
