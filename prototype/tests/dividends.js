// Dividend income: reading DSE declarations (split news, "rate of", no dividend, paid), states by date,
// next-12-month estimates, tax, the .ics file, and the real ACI declaration from the data.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.removeItem('ps_dv')});await p.reload();await p.waitForTimeout(200);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 const r=await p.evaluate(async()=>{
  const day=n=>{const t=dvToday()+n*864e5,d=new Date(t);return `${String(d.getUTCDate()).padStart(2,'0')}.${String(d.getUTCMonth()+1).padStart(2,'0')}.${d.getUTCFullYear()}`};
  const nm=n=>new Date(dvToday()+n*864e5).toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric',timeZone:'UTC'});
  const det={events:{dividend:[
   // split news: the part with the record date comes first in the list
   {date:nm(-5),title:'Dividend Declaration',body:`Venue: Digital Platform. Record Date: ${day(12)}. (cont.)`},
   {date:nm(-5),title:'Dividend Declaration',body:`The Board of Directors has recommended 35% Cash and 10% Stock Dividend for the year ended June 30, 2026. Date of AGM: ${day(40)}, Time: 11:00 AM,`},
   {date:nm(-60),title:'Interim Dividend Disbursement',body:'The Company has informed that it has disbursed the Interim Cash Dividend.'},
   {date:nm(-100),title:'Declaration of Interim Dividend',body:'The Board of Directors of the company has declared Interim Cash Dividend for the year 2026 at the rate of 50% of the paid-up capital.'},
   {date:nm(-400),title:'Dividend Declaration',body:'The Board of Directors has recommended 30% Cash Dividend for the year ended June 30, 2025.'}]}};
  const all=dvAll(det),rows=dvRows({code:'TEST',qty:100},det);
  const nodiv=dvRows({code:'N',qty:10},{events:{dividend:[{date:nm(-3),title:'Dividend Declaration',body:`The Board of Directors has recommended No Dividend for the year ended June 30, 2026. Date of AGM: ${day(30)}. Record Date: ${day(10)}.`}]}});
  const hist=dvRows({code:'H',qty:10},{events:{dividend:[]},profile:{dividends:[{year:2025,cash_pct:20,stock_pct:0}]}});
  const dates=['15.11.2026','15-Nov-2026','November 15, 2026','15 November 2026','15th Nov, 2026'].map(dvDate);
  const real=await dseDetail('ACI'),aci=real&&real.events&&(real.events.dividend||[]).length?dvLatest(real):'skip';
  return {all:all.map(x=>({cash:x.cash,stock:x.stock,interim:x.interim,rec:!!x.record,agm:!!x.agm,paid:!!x.paidOn})),rows:rows.map(x=>[x.kind,x.state,x.cash,x.bonus]),nodiv:nodiv.map(x=>[x.kind,x.state,x.cash]),hist:hist.map(x=>[x.kind,x.cash]),dates,
   aci:aci==='skip'?'skip':aci&&{cash:aci.cash,stock:aci.stock,rec:new Date(aci.record).toISOString().slice(0,10),agm:new Date(aci.agm).toISOString().slice(0,10)}}});
 out.r=r;
 check(r.all.length===3&&r.all[0].cash===35&&r.all[0].stock===10&&r.all[0].rec&&r.all[0].agm&&!r.all[0].paid,'split news joined: '+JSON.stringify(r.all[0]));
 check(r.all[1].cash===50&&r.all[1].interim&&r.all[1].paid,'interim "rate of" and paid: '+JSON.stringify(r.all[1]));
 check(JSON.stringify(r.rows)===JSON.stringify([['declared','upcoming',350,10],['declared','paid',500,0],['estimate','estimate',500,0]]),'rows: '+JSON.stringify(r.rows));
 check(r.nodiv.length===1&&r.nodiv[0][1]==='none'&&r.nodiv[0][2]===0,'no dividend');check(r.hist[0][0]==='estimate'&&r.hist[0][1]===20,'estimate from history');
 check(new Set(r.dates).size===1&&r.dates[0]===Date.UTC(2026,10,15),'date formats: '+r.dates);
// the real ACI file when the data has it (CI builds from offline fixtures without DSE news)
 check(r.aci==='skip'||r.aci&&r.aci.cash===15&&r.aci.stock===5&&r.aci.rec==='2026-11-19'&&r.aci.agm==='2026-12-28','ACI from DSE: '+JSON.stringify(r.aci));
 // the page with a portfolio: two holdings whose DSE news is given here, so the check does not depend on the day's data
 const setup=`(()=>{const codes=Object.keys(CO).filter(c=>CO[c].price>0).slice(0,2);const t=dvToday(),f=n=>{const d=new Date(t+n*864e5);return String(d.getUTCDate()).padStart(2,'0')+'.'+String(d.getUTCMonth()+1).padStart(2,'0')+'.'+d.getUTCFullYear()},nm=n=>new Date(t+n*864e5).toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric',timeZone:'UTC'});
  DSE_DETAIL[codes[0]]={events:{dividend:[{date:nm(-4),title:'Dividend Declaration',body:'The Board of Directors has recommended 15% Cash and 5% Stock Dividend for the year ended June 30, 2026. Date of AGM: '+f(50)+', Time: 11:30 AM. Record Date: '+f(17)+'.'}]},profile:{dividends:[]}};
  DSE_DETAIL[codes[1]]={events:{dividend:[{date:nm(-6),title:'Dividend Declaration and Others',body:'The Board of Directors has recommended 130% Cash Dividend for the year ended June 30, 2026. Date of AGM: '+f(43)+', Time: 10:00 AM. Record Date: '+f(14)+'.'}]},profile:{dividends:[]}};
  S.portfolio=[{code:codes[0],qty:100,cost:1},{code:codes[1],qty:150,cost:1}];save();DV_ROWS=null;return codes})()`;
 out.codes=await p.evaluate(setup);await p.evaluate(()=>{location.hash='dividends'});await p.waitForTimeout(600);
 // 100 x 10 x 15% = 150 and 150 x 10 x 130% = 1,950 -> 2,100; after 10% tax 1,890, after 15% 1,785
 const dec=await p.innerText('#dvDeclared');out.dec=dec;check(dec.replace(/[^\d]/g,'')==='1890','declared after tax: '+dec);
 await p.selectOption('#dv-tin','0');await p.waitForTimeout(150);check((await p.innerText('#dvDeclared')).replace(/[^\d]/g,'')==='1785','15% without TIN');
 const cells=await p.$$eval('#dvOut tbody tr',x=>x.map(r=>r.lastElementChild.textContent.trim()));check(cells.length===2&&cells.includes('5'),'rows with bonus shares: '+cells);
 const ics=await p.evaluate(()=>dvIcs());const c0=out.codes[0];check(ics&&/BEGIN:VCALENDAR/.test(ics)&&ics.includes('SUMMARY:'+c0+' record date (15% cash + 5% stock)')&&ics.includes('SUMMARY:'+out.codes[1]+' AGM')&&/DTSTART;VALUE=DATE:\d{8}/.test(ics)&&ics.includes('\r\n'),'ics');
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save()},l);await ph.evaluate(setup);await ph.evaluate(()=>{location.hash='dividends'});await ph.waitForTimeout(150);await ph.evaluate(()=>render(true));await ph.waitForTimeout(600);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l);if(!await ph.$('#dvDeclared'))fail.push('no result: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
