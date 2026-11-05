// Free and Premium: the plan page prices, the free limits (watchlist, alerts, compare, screener,
// dividend forecast, calendar export, cloud sync), the 7-day trial and what happens when it ends.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');['plan','trialEnd','paid','watch','alerts','compare','scf'].forEach(k=>localStorage.removeItem('ps_'+k));localStorage.setItem('ps_cur','"BDT"')});await p.reload();await p.waitForTimeout(200);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 await p.evaluate(()=>{location.hash='plans'});await p.waitForTimeout(300);let t=await p.innerText('main');
 check(t.includes('৳99')&&t.includes('৳999')&&t.includes('৳499')&&t.includes('৳799'),'prices on the plan page');check(/2 months free/.test(t)&&/Try free for 7 days/.test(t),'yearly saving and trial');
 // US dollar prices for people outside Bangladesh
 await p.click('[data-cur="USD"]');await p.waitForTimeout(200);t=await p.innerText('main');check(t.includes('$0.99')&&t.includes('$9.99')&&t.includes('$4.99')&&t.includes('$7.99')&&/USDT on BNB Smart Chain/.test(t)&&!/no payment is taken/.test(t),'US dollar prices, USDT note, no preview wording');
 await p.click('[data-cur="BDT"]');await p.waitForTimeout(200);check((await p.innerText('main')).includes('৳999'),'back to taka');
 const lim=await p.evaluate(()=>({...FREE,price:PRICE,pro:isPro()}));out.lim=lim;check(lim.watch===10&&lim.alerts===5&&lim.compare===2&&lim.scFilters===3&&lim.scRows===20&&!lim.pro,'free limits');
 // watchlist: 10
 const wl=await p.evaluate(()=>{const codes=Object.keys(CO).filter(c=>CO[c].price>0).slice(0,12);S.watch=[];save();render(true);
  codes.forEach(c=>{const x=document.createElement('button');x.dataset.watch=c;document.body.appendChild(x);x.click();x.remove()});return S.watch.length});
 check(wl===10,'watchlist stops at 10: '+wl);
 // alerts: 5
 const al=await p.evaluate(()=>{S.alerts={};S.watch.slice(0,6).forEach((sym,i)=>{alertModal(sym);const it=wlItem(sym);const a=document.querySelector('#al-above');if(a)a.value=String(Math.ceil(it.raw*2)+1);alSave(sym)});const r={n:Object.keys(S.alerts).length,msg:(document.querySelector('#al-msg')||{}).textContent||''};closeModal();return r});
 out.al=al;check(al.n===5&&/5 alerts/.test(al.msg),'alerts stop at 5');
 // compare: 2
 const cm=await p.evaluate(()=>{const c=Object.keys(CO).slice(0,3);cmpSet(c,false);return cmpList().length});check(cm===2,'compare 2 on Free');
 // screener: 3 filters, 20 rows
 await p.evaluate(()=>{SCF={...SC_DEFAULT,cat:'',peMax:200,yldMin:0.01,pnavMax:100,scoreMin:1};store.set('scf',SCF);location.hash='screener'});await p.waitForTimeout(500);
 const sc=await p.evaluate(()=>({rows:document.querySelectorAll('#sc-body tr').length,txt:document.getElementById('sc-count').textContent,used:scActive(scFree(SCF)).length,all:scActive(SCF).length}));out.sc=sc;
 check(sc.rows<=20&&sc.used===3&&sc.all>3&&/first 3 filters/.test(sc.txt),'screener limits: '+JSON.stringify(sc));
 // dividend export and sync are Premium
 await p.evaluate(()=>{location.hash='dividends'});await p.waitForTimeout(400);await p.click('[data-dvics]');await p.waitForTimeout(200);check(await p.evaluate(()=>location.hash)==='#plans','calendar export sends Free users to Plans');
 await p.evaluate(()=>{SYNC_READY=true;location.hash='profile'});await p.waitForTimeout(300);await p.evaluate(()=>{SYNC_READY=true;render(true)});await p.waitForTimeout(200);check(!!(await p.$('[data-syncin]'))&&/My account/.test(await p.innerText('#syncCard')),'a free user can sign in (the account carries Premium codes)');
 // trial: 7 days, then back to the free limits without deleting anything
 await p.evaluate(()=>{location.hash='plans'});await p.waitForTimeout(200);await p.click('[data-trial]');await p.waitForTimeout(200);
 const tr=await p.evaluate(()=>({pro:isPro(),days:Math.round((S.trialEnd-Date.now())/864e5),cm:(cmpSet(Object.keys(CO).slice(0,4),false),cmpList().length)}));out.tr=tr;check(tr.pro&&tr.days===7&&tr.cm===4,'trial gives Premium for 7 days');
 check(/Premium trial: 7 days left/.test(await p.innerText('main')),'trial banner');
 const end=await p.evaluate(()=>{S.alerts[S.watch[5]]={above:1e9,below:null,move:null,news:false};S.trialEnd=Date.now()-1000;save();render(true);return {pro:isPro(),alerts:Object.keys(S.alerts).length,watch:S.watch.length}});
 check(!end.pro&&end.alerts===6&&end.watch===10,'after the trial nothing is deleted: '+JSON.stringify(end));check(!(await p.$('[data-trial]')),'no second trial');
 // choosing Premium (preview, no payment)
 // the card checkout (still a preview); the USDT step that replaces it for now is tested in pay.js
 await p.evaluate(()=>{PAY.tg=''}); await p.click('[data-checkout]');await p.waitForTimeout(200);check(/৳999/.test(await p.innerText('.modal, [role=dialog]').catch(()=>'')),'checkout shows the yearly price');await p.click('[data-pay]');await p.waitForTimeout(200);check(await p.evaluate(()=>isPro()&&S.paid),'premium on');
 const keep=await p.evaluate(()=>{const d=syncData(),bk=bkCollect();syncApply({ps_watch:'["GP"]',ps_plan:'"free"'},1,'x');return {inSync:'ps_plan' in d||'ps_paid' in d,inBk:'ps_plan' in bk,plan:localStorage.getItem('ps_plan')}});
 check(!keep.inSync&&!keep.inBk&&keep.plan==='"premium"','the plan stays out of sync and backups and survives a sync: '+JSON.stringify(keep));
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save();location.hash='plans'},l);await ph.waitForTimeout(150);await ph.evaluate(()=>render(true));await ph.waitForTimeout(200);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l)}
 check((await ph.innerText('main')).includes('৳৯৯৯'),'Bangla digits in Bangla');
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
