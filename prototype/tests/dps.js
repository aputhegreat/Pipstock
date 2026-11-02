// DPS: maturity against an independent month-by-month sum, quarterly vs monthly, source tax by TIN,
// excise warning above Tk 4 lakh, the rate behind a quoted amount, phone width.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.removeItem('ps_dps')});await p.reload();await p.waitForTimeout(200);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 const r=await p.evaluate(()=>{
  // independent: 5,000 a month for 5 years at 11.25%, monthly compounding, deposit at the start of the month
  const i=0.1125/12;let fv=0;for(let m=0;m<60;m++)fv=(fv+5000)*(1+i);
  const closed=5000*((Math.pow(1+i,60)-1)/i)*(1+i);
  const g=dpsGrow({amt:5000,years:5,rate:11.25,comp:'m'}),q=dpsGrow({amt:5000,years:5,rate:11.25,comp:'q'});
  const t1=dpsNet({amt:5000,years:5,rate:11.25,comp:'m',tin:true,excise:0}),t0=dpsNet({amt:5000,years:5,rate:11.25,comp:'m',tin:false,excise:0});
  const back=dpsRateFor({amt:5000,years:5,comp:'m'},g.bal);
  const u=dpsNet({amt:4000,years:5,rate:11.25,comp:'m',tin:true,excise:500});return {fv,closed,g:g.bal,q:q.bal,dep:g.dep,t1:t1.tax,t0:t0.tax,int:g.int,back,over:t1.yrsOver,under:u.yrsOver,uexc:u.exc}});
 out.r=r;check(Math.abs(r.g-r.fv)<0.01&&Math.abs(r.g-r.closed)<0.01,'maturity matches the annuity-due formula');
 check(r.q<r.g&&r.q>r.dep,'quarterly a little less than monthly');check(Math.abs(r.t1-r.int*0.10)<0.01&&Math.abs(r.t0-r.int*0.15)<0.01,'source tax 10% / 15%');
 check(Math.abs(r.back-11.25)<0.001,'rate from a quoted amount: '+r.back);check(r.over===1&&r.under===0&&r.uexc===0,'excise only in years over 4 lakh');
 await p.evaluate(()=>{location.hash='dps'});await p.waitForTimeout(300);
 await p.fill('#dp-amt','5000');await p.selectOption('#dp-years','5');await p.fill('#dp-rate','11.25');await p.selectOption('#dp-comp','m');await p.selectOption('#dp-tin','1');await p.fill('#dp-excise','0');await p.waitForTimeout(150);
 const net=Math.round(r.g-r.int*0.10).toLocaleString('en-US');check((await p.innerText('#dpNet')).includes(net),'net on the page: '+net);
 await p.fill('#dp-amt','10000');await p.waitForTimeout(150);check(/over Tk 4 lakh/.test(await p.innerText('#dpOut')),'excise warning');
 await p.fill('#dp-quoted','800000');await p.waitForTimeout(150);check(/\d+\.\d\d% a year/.test(await p.innerText('#dpOut')),'quoted rate shown');
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save();location.hash='dps'},l);await ph.waitForTimeout(150);await ph.evaluate(()=>render(true));await ph.waitForTimeout(200);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l);if(!await ph.$('#dpNet'))fail.push('no result: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
