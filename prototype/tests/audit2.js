// Fixes from the second full audit, proven with the auditors' own inputs: a shareholding value that
// broke out of a style attribute, feed text with markup, a trial end date set years ahead, a paid
// user pressing "Switch to Free", a second trial after paid Premium, malformed saved drawings.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
(async()=>{const b=await chromium.launch();
 const page=async(mut)=>{const p=await b.newPage({viewport:{width:1280,height:900}});p.on('pageerror',e=>errs.push(e.message));
  await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
   if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});let body=fs.readFileSync(file);
   if(mut&&mut[f])body=JSON.stringify(mut[f](JSON.parse(body)));
   r.fulfill({body,contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
  await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(400);return p};
 // 1. shareholding value that closes the style attribute (no angle brackets needed)
 let p=await page({'/dse/GP.json':d=>{const sh=(d.profile||{}).shareholding||[];if(sh.length)sh[sh.length-1].sponsor='50;animation:pulse 1s" onanimationstart="window.PWN=1" x="';else (d.profile=d.profile||{}).shareholding=[{date:'2026',sponsor:'50;animation:pulse 1s" onanimationstart="window.PWN=1" x="'}];return d}});
 await p.evaluate(()=>{location.hash='company-gp'});await p.waitForTimeout(1500);check(!(await p.evaluate(()=>window.PWN)),'shareholding attribute breakout');
 // 2. markup in feed text never reaches the page as markup
 await p.close();p=await page({'/data.json':d=>{d.asof='x"><img src=x onerror=window.PWN=2>';const k=Object.keys(d.inst||{})[0];if(k){d.inst[k].src='<img src=x onerror=window.PWN=3>';d.inst[k].regime='" onmouseover="window.PWN=4';}
   const dse=d.dse||{};const c=Object.keys(dse)[0];if(c&&typeof dse[c]==='object'){dse[c].name='<img src=x onerror=window.PWN=5>';dse[c].sector='<img src=x onerror=window.PWN=6>'}
   if(Array.isArray(d.archive)&&d.archive[0])d.archive[0][1]='<img src=x onerror=window.PWN=7>';return d}});
 for(const r of ['home','markets','inst-xauusd','portfolio','archive','dse','brief'])await p.evaluate(r=>{location.hash=r},r),await p.waitForTimeout(250);
 check(!(await p.evaluate(()=>window.PWN))&&!(await p.evaluate(()=>!!document.querySelector('img[src="x"]'))),'feed text with markup: '+(await p.evaluate(()=>window.PWN)));
 await p.close();p=await page();
 // 3. Premium: a trial end set years ahead is not believed; a second trial after paid Premium is refused; a paid user cannot switch to Free
 let st=await p.evaluate(()=>{PREVIEW=false;S.plan='premium';S.paid=false;S.trialEnd=Date.now()+1e13;S.license=null;save();return isPro()});check(!st,'far-future trial gives Premium');
 st=await p.evaluate(()=>{S.trialEnd=Date.now()+3*864e5;save();return isPro()});check(st,'a real trial still works');
 st=await p.evaluate(()=>{S.trialEnd=null;store.set('trialUsed',null);S.license={p:'month',exp:Math.floor(Date.now()/1000)-60,user:'x'};S.plan='free';save();location.hash='plans';render();return !!document.querySelector('[data-trial]')});
 check(!st,'trial offered again after paid Premium ended');
 st=await p.evaluate(()=>{store.set('sync',{user:'alice_b',ek:'A'.repeat(44),ak:'a'.repeat(64)});S.license={p:'year',exp:Math.floor(Date.now()/1000)+86400*300,user:'alice_b'};S.plan='premium';save();render();const btn=document.querySelector('[data-setplan="free"]');if(btn)btn.click();return {pro:isPro(),dis:btn&&btn.disabled}});
 check(st.pro&&st.dis,'paid user can switch Premium off by mistake: '+JSON.stringify(st));
 check(await p.evaluate(()=>{S.plan='free';return isPro()}),'a live code counts whatever the plan setting says');
 // sync is paid-only on the live site; the trial does not sync
 check(await p.evaluate(()=>{S.license=null;S.plan='premium';S.trialEnd=Date.now()+864e5;return isPro()&&!canSync()}),'trial does not sync');
 // 4. malformed saved drawings do not break the chart
 await p.evaluate(()=>{PREVIEW=true;localStorage.setItem('ps_draw_xauusd',JSON.stringify([{type:'evil',pts:[{t:1,p:1},{t:2,p:2}]},{type:'long',pts:[{t:1,p:1}]},{type:'trend',pts:[{t:1e9,p:4000},{t:1.1e9,p:4100}],col:'red;background:url(x)'},'junk',null]));store.set('chartMode','analysis');location.hash='inst-xauusd'});
 await p.waitForTimeout(1500);check(await p.evaluate(()=>drawClean(JSON.parse(localStorage.getItem('ps_draw_xauusd'))).length===1&&drawClean(JSON.parse(localStorage.getItem('ps_draw_xauusd')))[0].col===undefined),'drawings cleaned');
 // 5. QA fixes: calculators refuse impossible trades, sessions follow winter time, search by keyboard, Bangla time and 404, dialog focus
 await p.evaluate(()=>{PREVIEW=true;S.plan='premium';save();location.hash='calculator'});await p.waitForTimeout(400);
 const calc=async(id,v)=>{await p.fill('#'+id,String(v));await p.waitForTimeout(150);return p.innerText('#calcOut')};
 if(await p.$('#c-sl')){const e=await p.inputValue('#c-entry');
  check(/stop cannot be the same/i.test(await calc('c-sl',e)),'stop = entry blocked');
  await p.fill('#c-sl',String(+e+10));check(/Risk per trade must be/i.test(await calc('c-risk',150)),'risk over 100% blocked');
  await p.fill('#c-risk','1');check(/target must be below/i.test(await calc('c-tp',+e+50)),'target on the wrong side blocked')}
 check(await p.evaluate(()=>{const n=new Date(Date.UTC(2026,10,9,12));const ny=sessAt('America/New_York',8,17,n);return new Date(ny.a+6*36e5).getUTCHours()===19}),'New York opens 7 PM Dhaka in winter');
 check(await p.evaluate(()=>{const n=new Date(Date.UTC(2026,6,15,12));const ny=sessAt('America/New_York',8,17,n);return new Date(ny.a+6*36e5).getUTCHours()===18}),'and 6 PM in summer');
 await p.fill('#q','যাকাত ক্যালকুলেটর');await p.waitForTimeout(200);await p.press('#q','Enter');await p.waitForTimeout(300);check(await p.evaluate(()=>location.hash==='#zakat'),'search Enter opens the zakat tool');
 await p.evaluate(()=>{S.lang='bn';save();location.hash='company-zzzz'});await p.waitForTimeout(300);check(/পেজটি পাওয়া যায়নি/.test(await p.innerText('main')),'Bangla 404');
 check(await p.evaluate(()=>/ঢাকা সময়/.test(asofL('Tue 03 Nov 2026 · 10:23 PM Dhaka time'))&&/[০-৯]/.test(asofL('Tue 03 Nov 2026 · 10:23 PM Dhaka time'))&&!/Nov|PM/.test(asofL('Tue 03 Nov 2026 · 10:23 PM Dhaka time'))),'Bangla data time');
 await p.evaluate(()=>{S.lang='en';save();S.plan='free';S.license=null;S.trialEnd=null;save();location.hash='plans'});await p.waitForTimeout(300);
 await p.focus('[data-checkout]');await p.keyboard.press('Enter');await p.waitForTimeout(200);
 check(await p.evaluate(()=>!!document.activeElement.closest('.modal')),'focus moves into the dialog');
 for(let i=0;i<12;i++)await p.keyboard.press('Tab');check(await p.evaluate(()=>!!document.activeElement.closest('.modal')),'Tab stays inside the dialog');
 await p.keyboard.press('Escape');await p.waitForTimeout(150);check(await p.evaluate(()=>document.activeElement&&document.activeElement.matches('[data-checkout]')),'focus comes back after closing');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.stack||e)]));process.exit(1)});
