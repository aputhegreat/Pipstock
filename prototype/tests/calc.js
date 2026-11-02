const {chromium}=require('playwright');const fs=require('fs');
const html=fs.readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
(async()=>{const b=await chromium.launch();
for(const [w,h] of [[1440,900],[390,844]]){
 const p=await b.newPage({viewport:{width:w,height:h}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local'))return r.fulfill({body:'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'+html+'</body></html>',contentType:'text/html'});if(u.startsWith('http'))return r.abort();return r.continue()});
 await p.goto('http://proto.local/#calculators');await p.waitForTimeout(300);if(errs.length){console.log('LOADERR',errs);process.exit(1)}await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]');await p.waitForTimeout(200);
 const txt=async s=>(await p.textContent(s)).replace(/\s+/g,' ').slice(0,260);
 const r={gold:await txt('#fxOut')};
 await p.selectOption('#fx-inst','eurusd');await p.selectOption('#fx-dir','buy');await p.fill('#fx-lots','1');r.eur=await txt('#fxOut');
 await p.selectOption('#fx-inst','usdjpy');r.jpy=await txt('#fxOut');
 await p.selectOption('#fx-acct','cent');await p.selectOption('#fx-inst','xauusd');await p.fill('#fx-lots','0.10');r.goldCent=await txt('#fxOut');
 if(w===1440)await p.screenshot({path:'calc-fx.png'});
 await p.click('[data-calctab="dse"]');await p.waitForTimeout(100);r.gp=await txt('#dseOut');
 await p.selectOption('#ds-code','BRACBANK');r.brac=await txt('#dseOut');
 await p.selectOption('#ds-mode','amt');await p.fill('#ds-amt','50000');r.amt=(await txt('#dseOut')).slice(0,120);
 const over=await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
 await p.screenshot({path:`calc-dse-${w}.png`,fullPage:w===390});
 if(w===1440)console.log(JSON.stringify(r,null,1));
 console.log(w,'overflow',over,'errors',JSON.stringify(errs));await p.close()}
await b.close()})();
