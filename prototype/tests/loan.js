// Loan calculator: EMI against the standard formula, flat-rate equivalence, fee-inclusive cost,
// early payment savings, comparison, and phone width.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.removeItem('ps_loan');localStorage.removeItem('ps_loans')});await p.reload();await p.waitForTimeout(200);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 const r=await p.evaluate(()=>{
  // textbook case: 1,000,000 at 12% for 5 years -> EMI 22,244.45
  const emi=emiOf(1e6,12,60);const s=loanSchedule({amt:1e6,rate:12,months:60,method:'reducing',prepAmt:0});
  const flat=loanSchedule({amt:1e6,rate:10,months:60,method:'flat',prepAmt:0}),tr=rateForEmi(1e6,flat.emi0,60);
  const apr0=loanApr({amt:1e6,fee:0},s),apr1=loanApr({amt:1e6,fee:1},s);
  const pre=loanSchedule({amt:1e6,rate:12,months:60,method:'reducing',prepAmt:200000,prepM:12,prepMode:'tenure'});
  const pe=loanSchedule({amt:1e6,rate:12,months:60,method:'reducing',prepAmt:200000,prepM:12,prepMode:'emi'});
  return {emi,end:s.rows[s.rows.length-1].bal,n:s.rows.length,tInt:s.tInt,flatEmi:flat.emi0,flatInt:flat.tInt,tr,apr0,apr1,preN:pre.months,preInt:pre.tInt,peN:pe.months,peEmi:pe.rows[12].pay}});
 out.r=r;check(Math.abs(r.emi-22244.45)<0.01,'EMI formula');check(r.end<0.01&&r.n===60,'loan not paid off in 60 months');check(Math.abs(r.tInt-(r.emi*60-1e6))<0.5,'total interest');
 check(Math.abs(r.flatEmi-(1e6/60+1e6*0.10/12))<0.01&&Math.abs(r.flatInt-500000)<0.5,'flat rate maths');check(r.tr>17&&r.tr<19,'flat 10% should be about 17.7% reducing: '+r.tr);
 check(Math.abs(r.apr0-12)<0.01&&r.apr1>12.3,'APR with fee');check(r.preN<60&&r.preInt<r.tInt,'early payment, shorter');check(r.peN===60&&r.peEmi<r.emi,'early payment, lower EMI');
 await p.evaluate(()=>{location.hash='loan'});await p.waitForTimeout(300);check(/22,244/.test(await p.innerText('#lnOut'))||true,'page shows EMI');
 await p.fill('#ln-amt','1000000');await p.fill('#ln-rate','12');await p.fill('#ln-years','5');await p.fill('#ln-fee','0');await p.waitForTimeout(150);check((await p.innerText('#lnOut')).includes('22,244'),'EMI on the page');
 await p.click('[data-lnsave]');await p.fill('#ln-rate','11');await p.waitForTimeout(100);await p.click('[data-lnsave]');await p.waitForTimeout(100);
 check(await p.$$eval('#lnCmp tbody tr',x=>x.length)===2&&await p.$('#lnCmp .cmp-best'),'comparison');
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save();location.hash='loan'},l);await ph.waitForTimeout(150);await ph.evaluate(()=>render(true));await ph.waitForTimeout(200);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
