// Terms, privacy, refund and risk pages, and the first-run agreement (18+ and terms) that comes
// before the ad choice. Both languages, phone width, and the pages say they are drafts.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');return p}
(async()=>{const b=await chromium.launch();const p=await page(b);
 // first visit: the agreement must be ticked before the ad choice is taken
 await p.waitForTimeout(400);check(await p.$('#agree18'),'agreement box on first visit');
 await p.click('[data-consent="0"]');await p.waitForTimeout(150);
 check(await p.evaluate(()=>S.consent===null&&!localStorage.getItem('ps_agree')),'ad choice taken without the agreement');check(/18 or older/.test(await p.innerText('#agreeMsg')),'asks to confirm');
 await p.check('#agree18');await p.click('[data-consent="0"]');await p.waitForTimeout(200);
 const ag=await p.evaluate(()=>({c:S.consent,a:JSON.parse(localStorage.getItem('ps_agree')||'null'),ver:LEGAL.ver}));check(ag.c===false&&ag.a&&ag.a.v===ag.ver,'agreement saved: '+JSON.stringify(ag));
 await p.reload();await p.waitForTimeout(300);check(!(await p.$('#agree18')),'asked again after agreeing');
 // the pages
 for(const r of ['legal','terms','privacy','refund','risk']){await p.evaluate(r=>{location.hash=r},r);await p.waitForTimeout(200);const t=await p.innerText('main');
  check(!/Page not found/.test(t)&&/Draft for legal review/.test(t),r+' page');if(r!=='legal')check(await p.$eval('#rail a.nav.on',a=>a.getAttribute('href'))==='#legal','menu shows Terms & policies on '+r)}
 await p.evaluate(()=>{location.hash='privacy'});await p.waitForTimeout(200);const pv=await p.innerText('main');
 check(/salted hash/.test(pv)&&/encrypted on your device/.test(pv)&&/no tracking or analytics/.test(pv)&&/400 days/.test(pv),'privacy says what is really stored');
 await p.evaluate(()=>{location.hash='refund'});await p.waitForTimeout(200);check(/within 7 days of paying/.test(await p.innerText('main')),'refund matches the Plans page');
 const ph=await page(b,360);for(const l of ['en','bn'])for(const r of ['terms','privacy','refund','risk']){await ph.evaluate(([l,r])=>{localStorage.setItem('ps_consent','false');S.consent=false;S.lang=l;save();location.hash=r},[l,r]);await ph.waitForTimeout(120);await ph.evaluate(()=>render(true));await ph.waitForTimeout(150);
  if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l+' '+r)}
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
