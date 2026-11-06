// The international launch, on the production address (pipstock.pages.dev served locally), so the live
// rules apply: English only with the language switch hidden, one US-dollar price list even for a
// visitor in Bangladesh, no Bangladesh-origin wording in the legal or plan pages, times in the
// visitor's own zone, "research and education only" on every page, and Bangla search questions
// answered in Bangla.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
(async()=>{const b=await chromium.launch();
 const page=async tz=>{const ctx=await b.newContext({timezoneId:tz,viewport:{width:1280,height:900}});const p=await ctx.newPage();p.on('pageerror',e=>errs.push(e.message));
  await p.addInitScript(()=>{window.WebSocket=function(){return{close(){},readyState:0}}});
  await p.route('**/*',r=>{const U=new URL(r.request().url());if(U.host!=='pipstock.pages.dev')return r.abort();const f=U.pathname==='/'?'/index.html':decodeURIComponent(U.pathname);const file=path.join(root,f);
   if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
  await p.goto('https://pipstock.pages.dev/');await p.waitForTimeout(700);return p};
 // a visitor in Bangladesh, who once chose Bangla
 let p=await page('Asia/Dhaka');
 const modal=await p.evaluate(()=>{const m=document.querySelector('.modal');return m?m.innerText:''});
 check(/research and education only/.test(modal)&&/not use it as the basis for trading decisions/.test(modal)&&!/[ঀ-৿]{3,}/.test(modal),'first-visit agreement');
 await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]').catch(()=>{});
 await p.evaluate(()=>{localStorage.setItem('ps_lang','"bn"')});await p.reload();await p.waitForTimeout(600);
 let st=await p.evaluate(()=>({lang:S.lang,hidden:[...document.querySelectorAll('.lang-seg')].every(x=>x.hidden),cur:planCur()}));
 check(st.lang==='en'&&st.hidden&&st.cur==='USD','English only, switch hidden, dollars in Bangladesh too: '+JSON.stringify(st));
 const BAD=/Dhaka time|UTC\+6|bKash|Nagad|SSLCommerz|lawyer in Bangladesh|laws of Bangladesh|Bangladesh Bank has warned|Bangladeshi residents|৳ Taka|[ঀ-৿]{3,}/;
 for(const r of ['home','plans','terms','privacy','refund','risk','legal','signals','calendar','methodology','learn','profile','us','crypto','inst-xauusd']){
  await p.evaluate(r=>{location.hash=r},r);await p.waitForTimeout(300);const t=await p.innerText('main');const m=t.match(BAD);
  check(!m,r+' shows "'+(m&&m[0])+'"');check(/for research and education only/i.test(t),r+' has no research-only note')}
 await p.evaluate(()=>{location.hash='plans'});await p.waitForTimeout(300);const pt=await p.innerText('main');
 check(pt.includes('$9.99')&&!/৳/.test(pt)&&!(await p.$('[data-cur]')),'one dollar price list');
 await p.evaluate(()=>{location.hash='signals'});await p.waitForTimeout(300);check(/not instructions to trade/.test(await p.innerText('main')),'signals page says study ideas');
 // Bangla in, Bangla out; English in, English out
 await p.fill('#q','যাকাত');await p.waitForTimeout(250);check(/যাকাত/.test(await p.innerText('#sres'))&&/পেজ/.test(await p.innerText('#sres')),'Bangla question, Bangla answer');
 await p.fill('#q','zakat');await p.waitForTimeout(250);check(/Zakat/.test(await p.innerText('#sres'))&&!/[ঀ-৿]/.test(await p.innerText('#sres')),'English question, English answer');
 await p.fill('#q','কিছুইনাইএখানে');await p.waitForTimeout(250);check(/মেলেনি/.test(await p.innerText('#sres')),'Bangla no-match message');
 // a visitor in New York sees New York times
 await p.context().close();p=await page('America/New_York');await p.check('#agree18').catch(()=>{});await p.click('[data-consent="0"]').catch(()=>{});await p.waitForTimeout(200);
 st=await p.evaluate(()=>{const g=Date.parse(LIVE.generated);return {asof:asofL(),want:new Date(g).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',timeZone:'America/New_York'})}});
 check(st.asof.includes(st.want)&&/your time/.test(st.asof),'data time in the visitor\'s zone: '+JSON.stringify(st));
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.stack||e)]));process.exit(1)});
