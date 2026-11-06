// Country choice on the production address: picked on the first visit (guessed from the time zone),
// Bangladesh shows DSE and the taka tools with forex and crypto off until the visitor consents,
// other countries get forex, crypto, US stocks and their own index, with DSE off but available.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
(async()=>{const b=await chromium.launch();
 const page=async tz=>{const ctx=await b.newContext({timezoneId:tz,viewport:{width:1280,height:900}});const p=await ctx.newPage();p.on('pageerror',e=>errs.push(e.message));
  await p.addInitScript(()=>{window.WebSocket=function(){return{close(){},readyState:0}}});
  await p.route('**/*',r=>{const U=new URL(r.request().url());if(U.host!=='pipstock.pages.dev')return r.abort();const f=U.pathname==='/'?'/index.html':decodeURIComponent(U.pathname);const file=path.join(root,f);
   if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
  await p.goto('https://pipstock.pages.dev/');await p.waitForTimeout(700);return p};
 const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(250);return p.innerText('main')};
 const nav=p=>p.evaluate(()=>[...document.querySelectorAll('#rail .nav')].map(a=>a.getAttribute('href')).join(' '));
 // Bangladesh
 let p=await page('Asia/Dhaka');
 check(await p.$eval('#ctrySel',s=>s.value)==='BD','Dhaka time zone guesses Bangladesh');
 await p.check('#agree18');await p.click('[data-consent="0"]');await p.waitForTimeout(200);
 let st=await p.evaluate(()=>({c:S.country,m:S.markets,main:S.mainMarket,saved:localStorage.getItem('ps_country')}));
 check(st.c==='BD'&&!st.m.fx&&!st.m.crypto&&st.m.dse&&st.main==='dse'&&st.saved==='"BD"','BD defaults '+JSON.stringify(st));
 let n=await nav(p);check(/#dse/.test(n)&&/#gold/.test(n)&&/#ipo/.test(n)&&!/#markets\b/.test(n)&&!/#crypto/.test(n),'BD menu '+n);
 let t=await go(p,'crypto');check(/turned off/.test(t)&&/restricted/.test(t)&&/research and education only/i.test(t),'crypto gated for BD');
 await p.click('[data-mkton="crypto"]');await p.waitForTimeout(150);check(!!(await p.$('#fxok1')),'consent dialog opens');
 await p.click('[data-fxyes]');await p.waitForTimeout(100);check(!(await p.evaluate(()=>S.markets.crypto)),'no consent without the tick');
 await p.check('#fxok1');await p.click('[data-fxyes]');await p.waitForTimeout(250);
 st=await p.evaluate(()=>({ok:S.fxok,m:S.markets}));check(st.ok&&st.m.crypto&&!st.m.fx,'consent turns on only crypto '+JSON.stringify(st));
 t=await go(p,'crypto');check(!/turned off/.test(t)&&/Bitcoin/.test(t),'crypto page after consent');
 await go(p,'profile');await p.check('[data-mkt="fx"]');await p.waitForTimeout(150);check(await p.evaluate(()=>S.markets.fx),'after consent forex turns on directly');
 // a fresh BD visitor ticking forex in Profile gets the dialog
 await p.evaluate(()=>{localStorage.removeItem('ps_fxok');S.fxok=false;applyCountry('BD');render(true)});await p.waitForTimeout(150);
 await p.check('[data-mkt="fx"]').catch(()=>{});await p.waitForTimeout(150);
 check(!(await p.evaluate(()=>S.markets.fx))&&!!(await p.$('#fxok1')),'Profile forex tick asks for consent');
 await p.context().close();
 // United Kingdom
 p=await page('Europe/London');check(await p.$eval('#ctrySel',s=>s.value)==='GB','London guesses GB');
 await p.check('#agree18');await p.click('[data-consent="0"]');await p.waitForTimeout(250);
 st=await p.evaluate(()=>({m:S.markets,main:S.mainMarket}));check(st.m.fx&&st.m.crypto&&st.m.us&&!st.m.dse&&st.main==='fx','GB defaults '+JSON.stringify(st));
 t=await go(p,'home');check(/Your market: London Stock Exchange/.test(t)&&/FTSE 100/.test(t),'GB index card');
 check(!!(await p.$('iframe.tv-frame-quote[srcdoc*="TVC:UKX"]')),'FTSE frame');
 n=await nav(p);check(!/#dse/.test(n)&&!/#gold/.test(n)&&!/#savings/.test(n)&&/#markets/.test(n),'GB menu '+n);
 t=await go(p,'tools');check(!/Savings comparison/.test(t)&&/Loan/.test(t),'tools hub hides taka tools');
 t=await go(p,'dse');check(/turned off/.test(t)&&!/restricted/.test(t),'DSE gated, no restriction wording');
 await p.click('[data-mkton="dse"]');await p.waitForTimeout(250);check(await p.evaluate(()=>S.markets.dse)&&!/turned off/.test(await p.innerText('main')),'DSE opt-in');
 // change country in Profile
 await go(p,'profile');await p.selectOption('#ctryProf','US');await p.waitForTimeout(250);
 st=await p.evaluate(()=>({c:S.country,main:S.mainMarket,dse:S.markets.dse}));check(st.c==='US'&&st.main==='us'&&!st.dse,'Profile country change '+JSON.stringify(st));
 t=await go(p,'home');check(/S&P 500/.test(t)&&/Nasdaq 100/.test(t),'US index card');
 await p.context().close();
 // an existing user (consent already given) is asked on Home, and nothing is gated until they choose
 p=await page('UTC');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_agree','{"v":1}')});await p.reload();await p.waitForTimeout(600);
 t=await go(p,'home');check(/Which country are you in\?/.test(t)&&!(await p.$('.modal')),'existing user asked on Home');
 check(!/turned off/.test(await go(p,'dse')),'no gating before a choice');
 await go(p,'home');await p.selectOption('#ctryHome','IN');await p.click('[data-ctrysave="ctryHome"]');await p.waitForTimeout(250);
 t=await p.innerText('main');check(/NSE and BSE/.test(t)&&/Nifty 50/.test(t)&&!/Which country/.test(t),'India chosen on Home');
 // the option names are full English names
 check(await p.evaluate(()=>ctryName('BD')==='Bangladesh'&&ctryName('GB')==='United Kingdom'&&ISO2.length>190),'country names');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.stack||e)]));process.exit(1)});
