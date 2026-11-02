// Screener, portfolio and alerts: filters and presets match what is shown, saved screens and CSV
// downloads work, buys merge into one holding, sells record realised P/L, alerts validate their
// levels, fire once (and only once) when a condition is met, and every screen fits a phone.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');
const fail=[],errs=[];const check=(ok,what)=>{if(!ok)fail.push(what)};
async function serve(p){await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();let f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);
 const file=path.join(root,f);if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});
 r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})})}
async function page(ctx,w=1280,init){const p=await ctx.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))errs.push(m.text())});
 await serve(p);await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_plan','"premium"')});if(init)await p.evaluate(init);await p.reload();await p.waitForTimeout(200);return p}
const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(250)};
const txt=async(p,sel)=>p.evaluate(s=>{const e=document.querySelector(s);return e?e.innerText:null},sel);
async function download(p,sel){const [d]=await Promise.all([p.waitForEvent('download',{timeout:5000}),p.click(sel)]);const f=await d.path();return {name:d.suggestedFilename(),body:fs.readFileSync(f,'utf8')}}
(async()=>{const b=await chromium.launch();const ctx=await b.newContext({acceptDownloads:true});const out={};
 const p=await page(ctx);
 // ---------- screener ----------
 await go(p,'screener');
 const tot=await p.evaluate(()=>Object.keys(CO).length);out.companies=tot;
 check(/\d+ of \d+ companies match/.test(await txt(p,'#sc-count')),'screener count missing');
 check(!(await p.$('.lock .blur #sc-body')),'screener is still locked for free users');
 await p.click('[data-scp="dividend"]');await p.waitForTimeout(200);
 const div=await p.evaluate(()=>{const r=scRows();return {n:r.length,ok:r.every(o=>o.cat==='A'&&o.yld>=5&&sxOf(o).streak>=3&&o.turn>=1),shown:document.querySelectorAll('#sc-body tr.link').length,count:document.querySelector('#sc-count').innerText,on:!!document.querySelector('[data-scp="dividend"].on')}});
 out.dividend=div;check(div.ok,'dividend preset shows a company that does not match');check(div.shown===Math.min(60,div.n),'dividend preset row count');check(div.count.startsWith(div.n+' of'),'count text does not match the rows');check(div.on,'preset chip not highlighted');
 for(const id of ['value','liquid','quality','momentum','oversold','low52']){await p.click(`[data-scp="${id}"]`);await p.waitForTimeout(120);
  const r=await p.evaluate(()=>({n:scRows().length,shown:document.querySelectorAll('#sc-body tr.link').length}));out[id]=r.n;check(r.shown===Math.min(60,r.n),id+' preset rows')}
 // Shariah screen: preset shows only passing companies; a company page explains the result
 await p.click('[data-scp="shariah"]');await p.waitForTimeout(150);
 const sh=await p.evaluate(()=>{const r=scRows();return {n:r.length,ok:r.every(o=>o.sh&&o.sh.s==='pass'),badges:document.querySelectorAll('#sc-body .sh-b').length,shown:document.querySelectorAll('#sc-body tr.link').length,
  any:Object.values(CO).some(o=>o.sh),pass:Object.keys(CO).find(c=>CO[c].sh&&CO[c].sh.s==='pass'&&CO[c].detail),fail:Object.keys(CO).find(c=>CO[c].sh&&CO[c].sh.s==='fail'&&CO[c].detail)}});out.shariah=sh;
 if(sh.any){check(sh.ok,'Shariah preset shows a company that does not pass');check(sh.badges===sh.shown,'Shariah badge missing on rows');
  for(const c of [sh.pass,sh.fail].filter(Boolean)){await go(p,'company-'+c.toLowerCase());await p.waitForSelector('#cf-shariah',{timeout:8000}).catch(()=>{});const t=await txt(p,'#cf-shariah')||'';
   check(/Shariah screen/.test(t)&&/not a fatwa/.test(t)&&t.split('\n').length>3,'Shariah card on '+c)}
  await go(p,'screener')}
 await p.click('#sc-reset');await p.waitForTimeout(150);
 await p.fill('#sc-q','zzzzqqq');await p.waitForTimeout(150);check(/No company matches/.test(await txt(p,'#sc-body')),'empty result message');
 await p.fill('#sc-q','');await p.fill('#sc-peMax','10');await p.fill('#sc-peMin','0.1');await p.waitForTimeout(150);
 const pe=await p.evaluate(()=>scRows().every(o=>o.pe>0&&o.pe<=10));check(pe,'P/E range filter');
 await p.click('button[data-sort="pe"]');await p.waitForTimeout(150);
 const order=await p.evaluate(()=>[...document.querySelectorAll('#sc-body tr.link td:nth-child(6)')].map(td=>parseFloat(td.innerText)).filter(Number.isFinite));
 check(order.every((v,i)=>!i||Math.abs(v)<=Math.abs(order[i-1])+1e-9)||order.every((v,i)=>!i||v>=order[i-1]),'P/E sort order');
 await p.click('[data-scsave]');await p.fill('#scs-name','Cheap');await p.click('[data-scsaveok]');await p.waitForTimeout(150);
 await p.reload();await p.waitForTimeout(250);check(await p.$('[data-scload="0"]'),'saved screen lost after reload');
 check((await p.inputValue('#sc-peMax'))==='10','filters lost after reload');
 const csv=await download(p,'[data-sccsv]');out.screenCsv=csv.name;check(/^﻿?code,name,sector/.test(csv.body),'screener CSV header');
 check(csv.body.trim().split(/\r?\n/).length-1===await p.evaluate(()=>scRows().length),'screener CSV row count');
 await p.click('#sc-reset');await p.waitForTimeout(100);
 // ---------- portfolio ----------
 await go(p,'portfolio');
 if(await p.$('#pf-clear')){await p.click('#pf-clear');await p.waitForTimeout(150)}
 check(/No holdings yet/.test(await txt(p,'#view')),'empty portfolio message');
 const codes=await p.evaluate(()=>Object.keys(CO).filter(c=>CO[c].price>0).slice(0,3));const c0=codes[0];
 const add=async(c,q,cost)=>{await p.fill('#pf-code',c);await p.fill('#pf-qty',String(q));await p.fill('#pf-cost',String(cost));await p.click('#pfForm button[type=submit]');await p.waitForTimeout(150)};
 await add(c0,100,10);await add(c0,100,20);await add(codes[1],50,5);
 let pf=await p.evaluate(()=>S.portfolio.map(h=>[h.code,h.qty,h.cost]));out.merged=pf;
 check(pf.length===2&&pf[0][1]===200&&Math.abs(pf[0][2]-15)<1e-9,'second buy did not merge into one holding');
 await p.click('[data-pfsell="0"]');await p.fill('#ps-qty','50');await p.fill('#ps-price','18');await p.waitForTimeout(80);
 const prev=await txt(p,'#ps-msg');check(/after the sell fee/.test(prev),'sell preview');
 await p.click('[data-pfsellok="0"]');await p.waitForTimeout(150);
 pf=await p.evaluate(()=>({h:S.portfolio[0],r:S.realized[0],fee:dseFee()}));out.sold=pf.r;
 check(pf.h.qty===150,'sell did not reduce quantity');check(pf.r&&Math.abs(pf.r.pl-(50*18*(1-pf.fee/100)-50*15))<0.01,'realised P/L wrong');
 check(/Sold/.test(await txt(p,'#view')),'sold table missing');
 await p.click('[data-pfsell="0"]');await p.fill('#ps-qty','9999');await p.waitForTimeout(80);await p.click('[data-pfsellok="0"]');await p.waitForTimeout(80);
 check(await p.$('#ps-msg')&&/Enter a quantity/.test(await txt(p,'#ps-msg')),'oversell accepted');await p.click('[data-close]');
 await p.click('[data-pfedit="0"]');await p.fill('#pe-qty','120');await p.click('[data-pfeditok="0"]');await p.waitForTimeout(120);
 check(await p.evaluate(()=>S.portfolio[0].qty)===120,'edit did not save');
 const pcsv=await download(p,'[data-pfcsv]');check(/^﻿?code,qty,avg_cost/.test(pcsv.body)&&pcsv.body.includes(c0),'portfolio CSV');
 out.kpi=(await txt(p,'.pf-kpi')||'').replace(/\n/g,' ');check(/Today/.test(out.kpi)&&/Realised/.test(out.kpi),'portfolio summary');
 const live=await p.evaluate(()=>!!(LIVE&&LIVE.dse_market&&LIVE.dse_market.history&&LIVE.dse_market.history.length>=5));
 if(live){await p.waitForFunction(()=>{const e=document.querySelector('#pfPerf');return e&&!/Loading/.test(e.innerText)},{timeout:10000}).catch(()=>{});out.perf=(await txt(p,'#pfPerf')||'').slice(0,120).replace(/\n/g,' ');check(!/Loading/.test(out.perf),'performance chart never finished')}
 // ---------- alerts ----------
 const sym=c0,price=await p.evaluate(c=>CO[c].price,sym);
 await go(p,'alerts');await p.fill('#al-sym',sym);await p.click('#alForm button[type=submit]');await p.waitForTimeout(120);
 await p.fill('#al-above',String(+(price*0.5).toFixed(2)));await p.click(`[data-alsave="${sym}"]`);await p.waitForTimeout(80);
 check(/must be higher/.test(await txt(p,'#al-msg')||''),'above level below price accepted');
 await p.fill('#al-above',String(+(price*1.2).toFixed(2)));await p.click(`[data-alsave="${sym}"]`);await p.waitForTimeout(150);
 check(await p.evaluate(s=>!!S.alerts[s]&&S.alerts[s].above>0,sym),'alert not saved');check((await txt(p,'#view')).includes(sym),'alert not listed');
 check(await p.evaluate(()=>S.alertLog.length)===0,'a new alert fired at once');
 // a level reached since it was set: stored below today's price, then fresh data loads
 const p3=await page(ctx,1280,`localStorage.setItem('ps_alerts',JSON.stringify({${JSON.stringify(sym)}:{above:${+(price*0.9).toFixed(2)}}, ${JSON.stringify(codes[2]||codes[1])}:{move:0.0001}}));localStorage.removeItem('ps_alertLog');localStorage.removeItem('ps_alertSeen')`);
 const fired=await p3.evaluate(()=>({log:S.alertLog.map(e=>e.en),left:S.alerts,bell:document.querySelector('#bellN').hidden?0:+document.querySelector('#bellN').textContent}));out.fired=fired;
 const moveSym=codes[2]||codes[1],moved=await p3.evaluate(c=>Math.abs(CO[c].chg||0)>=0.0001,moveSym);
 check(fired.log.some(t=>t.startsWith(sym+' is at')),'price alert did not fire');check(!fired.left[sym],'price alert did not switch off after firing');
 check(fired.log.length===(moved?2:1),'move alert count');check(fired.bell===fired.log.length,'bell count');
 await p3.reload();await p3.waitForTimeout(200);check(await p3.evaluate(()=>S.alertLog.length)===fired.log.length,'alert fired twice');
 await go(p3,'alerts');check(/Inbox/.test(await txt(p3,'#view'))&&(await txt(p3,'#view')).includes(sym+' is at'),'inbox');await p3.waitForTimeout(100);
 await go(p3,'home');check(await p3.evaluate(()=>document.querySelector('#bellN').hidden),'bell still shows after reading');
 // news alerts start from now: existing stories do not fire
 const nsym=await p3.evaluate(()=>{const x=NEWS_DATA.find(n=>Array.isArray(n.co)&&n.co.some(c=>CO[c]));return x?x.co.find(c=>CO[c]):null});
 if(nsym){await p3.evaluate(()=>{S.alertLog=[];save()});await p3.evaluate(s=>alertModal(s),nsym);await p3.check('#al-news');await p3.click(`[data-alsave="${nsym}"]`);await p3.waitForTimeout(100);
  await p3.reload();await p3.waitForTimeout(200);check(await p3.evaluate(()=>S.alertLog.length)===0,'old news fired a new news alert');out.news=nsym}
 await ctx.grantPermissions(['clipboard-read','clipboard-write'],{origin:'http://proto.local'});
 await go(p3,'alerts');
 // Telegram linking from the page
 check(await p3.$('#tgCard button[disabled]'),'link buttons active without a bot name');
 await p3.fill('#tg-bot','not a bot');await p3.click('#tgForm button[type=submit]');await p3.waitForTimeout(80);check(/not a bot username/.test(await txt(p3,'#tg-msg')),'bad bot name accepted');
 await p3.fill('#tg-bot','https://t.me/@PipstockAlertsBot');await p3.click('#tgForm button[type=submit]');await p3.waitForTimeout(150);
 const tg=await p3.evaluate(()=>({bot:S.tgBot,link:(document.querySelector('[data-tglink]')||{}).href,send:(document.querySelector('[data-tgsend]')||{}).href,line:(document.querySelector('.tg-line')||{}).textContent}));out.tg=tg;
 check(tg.bot==='PipstockAlertsBot'&&tg.link==='https://t.me/PipstockAlertsBot?start=pipstock'&&tg.send==='https://t.me/PipstockAlertsBot','Telegram links');
 check(/^\/alerts /.test(tg.line)&&tg.line.includes(nsym?nsym+':news':'/alerts'),'alerts line');
 const engineLine=tg.line.split(' ').slice(1).every(x=>/^[A-Z0-9&.-]{1,20}(>|<|~)\d+(\.\d+)?$|^[A-Z0-9&.-]{1,20}:(news|signals)$/.test(x));check(engineLine,'alerts line not in the bot format: '+tg.line);
 await p3.evaluate(()=>{window.open=()=>null});
 const [pop]=await Promise.all([ctx.waitForEvent('page',{timeout:3000}).catch(()=>null),p3.click('[data-tgsend]')]);if(pop)await pop.close();await p3.waitForTimeout(150);
 const clip=await p3.evaluate(()=>navigator.clipboard.readText()).catch(()=>null);out.tgClip=clip;check(clip===tg.line||await p3.$('.modal textarea'),'alerts line not copied');
 if(await p3.$('[data-close]'))await p3.click('[data-close]').catch(()=>{});
 await p3.click('.tg-more summary');await p3.click('[data-alcopy]');await p3.waitForTimeout(150);
 let rules=await p3.evaluate(()=>navigator.clipboard.readText()).catch(()=>null);if(!rules||rules[0]!=='[')rules=await p3.evaluate(()=>{const t=document.querySelector('.modal textarea');return t?t.value:null});out.rules=rules;
 check(rules&&Array.isArray(JSON.parse(rules))&&JSON.parse(rules).every(r=>typeof r.sym==='string'),'copied rules are not the engine format');
 // junk in storage must not break anything
 const p4=await page(ctx,1280,`localStorage.setItem('ps_alerts','{"GP":{"above":"x","move":-3},"NOPE":{"above":1}}');localStorage.setItem('ps_alertLog','[1,null,{"id":5}]');localStorage.setItem('ps_realized','{"a":1}');localStorage.setItem('ps_screens','[{"n":""},{"n":"x","f":{"peMax":"abc","cat":"Q"}}]');localStorage.setItem('ps_scf','[1,2]')`);
 for(const h of ['screener','portfolio','alerts'])await go(p4,h);
 // phone width and Bangla
 const ph=await page(ctx,360);const over=[];
 for(const lang of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save()},lang);for(const h of ['screener','portfolio','alerts']){await go(ph,h);await ph.evaluate(()=>render(true));await ph.waitForTimeout(150);
  if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))over.push(lang+':'+h)}}
 out.phone=over;check(!over.length,'wider than a phone: '+over.join(', '));
 console.log(JSON.stringify(out));
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));
 await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
