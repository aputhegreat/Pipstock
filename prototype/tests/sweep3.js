const {chromium}=require('playwright');const fs=require('fs');
const LIB=fs.readFileSync((d=>[d,require('path').join(d,'dist')].map(x=>require('path').join(x,'lightweight-charts.standalone.production.js')).find(f=>fs.existsSync(f)))(require('path').dirname(require.resolve('lightweight-charts/package.json').replace(/package\.json$/,'dist/lightweight-charts.standalone.production.js'))),'utf8');
(async()=>{const b=await chromium.launch();const html=fs.readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
async function page(w,h){const p=await b.newPage({viewport:{width:w,height:h}});await p.addInitScript(()=>{window.WebSocket=function(){const o={close(){},send(){}};setTimeout(()=>o.onerror&&o.onerror(new Event('error')),0);return o}});  // no outside connections in tests
const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error')errs.push(m.text())});
 await p.route('**/*',r=>{const u=r.request().url();if(u.includes('lightweight-charts'))return r.fulfill({body:LIB,contentType:'application/javascript'});if(u.startsWith('http://proto.local'))return r.fulfill({body:'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+html+'</body></html>',contentType:'text/html'});if(u.startsWith('http'))return r.abort();return r.continue()});
 await p.goto('http://proto.local/index.html');
 await p.waitForTimeout(300);await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]');await p.evaluate(()=>document.querySelector('#plan-pro').click());return{p,errs}}
const {p,errs}=await page(1440,900);
await p.evaluate(()=>location.hash='chart-xauusd');await p.waitForTimeout(800);
const box=await (await p.$('.sc-main')).boundingBox();
// trend line by drag
await p.click('[data-tool="trend"]');await p.mouse.move(box.x+200,box.y+300);await p.mouse.down();await p.mouse.move(box.x+500,box.y+150,{steps:8});await p.mouse.up();
// hline click
await p.click('[data-tool="hline"]');await p.mouse.click(box.x+400,box.y+200);
// long position
await p.click('[data-tool="long"]');await p.mouse.click(box.x+700,box.y+260);
// fib two-click
await p.click('[data-tool="fib"]');await p.mouse.click(box.x+150,box.y+380);await p.mouse.move(box.x+350,box.y+120);await p.mouse.click(box.x+350,box.y+120);
// select trend and drag it
await p.mouse.move(box.x+350,box.y+225);await p.mouse.down();await p.mouse.move(box.x+380,box.y+260,{steps:5});await p.mouse.up();
const nd=await p.evaluate(()=>JSON.parse(localStorage.getItem('ps_draw_xauusd')||'[]').map(d=>d.type));
await p.waitForTimeout(2500);
await p.locator('.sc-ind summary').click();await p.check('[data-ind="rsi"]');await p.check('[data-ind="bb"]');await p.locator('.sc-ind summary').click();
await p.waitForTimeout(500);await p.screenshot({path:'c-desk.png'});
await p.click('[data-sctf="5m"]');await p.selectOption('.sc-type','ha');await p.waitForTimeout(400);
await p.evaluate(()=>location.hash='company-gp');await p.waitForTimeout(800);await p.screenshot({path:'c-gp.png'});
await p.evaluate(()=>location.hash='inst-btcusd');await p.waitForTimeout(500);
await p.evaluate(()=>location.hash='home');await p.waitForTimeout(300);
console.log('desktop errors',JSON.stringify(errs),'drawings',JSON.stringify(nd));
const m=await page(390,844);await m.p.evaluate(()=>location.hash='company-gp');await m.p.waitForTimeout(900);
const ov=await m.p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);await m.p.screenshot({path:'c-mob.png'});
console.log('mobile errors',JSON.stringify(m.errs),'overflow',ov);await b.close()})();
