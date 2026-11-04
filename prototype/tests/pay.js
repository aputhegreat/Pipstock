// USDT payment: shown to every visitor (Bangladesh too, the owner's choice for now) once a Telegram
// contact is set; the QR on the page decodes to exactly the published address; the amount is the
// US dollar price of the chosen plan.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');const jsQR=require('jsqr');
const ADDR='0x874201a24d1f64ad4a7203d21cea84f9beeaefef';
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,tz){const ctx=await b.newContext({timezoneId:tz,viewport:{width:1280,height:900},deviceScaleFactor:2});const p=await ctx.newPage();p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(300);return p}
(async()=>{const b=await chromium.launch();
 // the published address and the QR inside the page source
 const src=await (async()=>{const p=await page(b,'Europe/London');const r=await p.evaluate(()=>({addr:PAY.addr,net:PAY.net,tg:PAY.tg}));await p.close();return r})();
 check(src.addr===ADDR&&/BEP20/.test(src.net)&&src.tg==='pipstock','address and network: '+JSON.stringify(src));
 // without a Telegram contact nothing is shown, so nobody can pay with no way to claim Premium
 let p=await page(b,'Europe/London');await p.evaluate(()=>{PAY.tg='';S.plan='free';save();location.hash='plans'});await p.waitForTimeout(300);
 await p.click('[data-checkout]');await p.waitForTimeout(200);check(!(await p.$('[data-paycrypto]')),'hidden while no contact is set');await p.close();
 // Bangladesh time zone, prices in taka: shown too, and the USDT amount is the dollar price
 p=await page(b,'Asia/Dhaka');await p.evaluate(()=>{S.plan='free';save();location.hash='plans'});await p.waitForTimeout(300);
 check(/USDT on BNB Smart Chain/.test(await p.innerText('main')),'USDT note in Bangladesh');await p.click('[data-checkout]');await p.waitForTimeout(200);
 await p.check('input[name=bill][value=year]');await p.click('[data-paycrypto]');await p.waitForTimeout(300);
 const bd=await p.evaluate(()=>document.querySelector('.modal').textContent);check(/Pay 9\.99 USDT/.test(bd)&&/@pipstock\b/.test(bd),'Bangladesh checkout in USDT: '+bd.slice(0,80));await p.close();
 // outside Bangladesh
 p=await page(b,'Europe/London');await p.evaluate(()=>{store.set('cur',null);S.plan='free';save();location.hash='plans'});await p.waitForTimeout(300);
 check(/USDT on BNB Smart Chain/.test(await p.innerText('main')),'plans page mentions USDT');
 await p.click('[data-checkout]');await p.waitForTimeout(200);await p.check('input[name=bill][value=month]');await p.click('[data-paycrypto]');await p.waitForTimeout(300);
 const m=await p.evaluate(()=>{const md=document.querySelector('.modal');return{t:md.textContent,addr:$('#payAddr').textContent,tg:[...md.querySelectorAll('a[href^="https://t.me/"]')].map(a=>a.getAttribute('href'))}});
 check(/Pay 0\.99 USDT/.test(m.t)&&/at least 0\.99 USDT/.test(m.t)&&/\(month\)/.test(m.t),'amount follows the plan: '+m.t.slice(0,120));
 check(m.addr===ADDR&&m.tg.length===2&&m.tg.every(h=>h==='https://t.me/pipstock'),'address and Telegram link: '+JSON.stringify(m));
 check(/cannot be recovered/.test(m.t)&&/0x8742/.test(m.t)&&/eaefef/.test(m.t),'network warning');
 check(await p.evaluate(()=>S.plan==='free'),'paying does not switch Premium on by itself');
 // the QR as drawn on the page decodes to the address
 const img=await p.evaluate(()=>new Promise((res,rej)=>{const svg=document.querySelector('.pay-qr svg').outerHTML,im=new Image();im.onload=()=>{const c=document.createElement('canvas');c.width=c.height=330;const x=c.getContext('2d');x.imageSmoothingEnabled=false;x.drawImage(im,0,0,330,330);res({w:330,d:Array.from(x.getImageData(0,0,330,330).data)})};im.onerror=rej;im.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg)}));
 const q=jsQR(new Uint8ClampedArray(img.d),img.w,img.w);
 check(q&&q.data===ADDR,'QR decodes to the address: '+(q&&q.data));
 await p.click('[data-copyaddr]');await p.waitForTimeout(200);
 // phone: the dialog fits
 await p.setViewportSize({width:360,height:740});await p.waitForTimeout(200);check(await p.evaluate(()=>document.querySelector('.modal').scrollWidth<=document.querySelector('.modal').clientWidth+1),'fits a phone');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
