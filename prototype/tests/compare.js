// Company comparison: add from the page, a company page and the screener; the table marks the
// better value per row; the shared link restores the set; the chart draws; it fits a phone.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))errs.push(m.text())});
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_plan','"premium"');localStorage.removeItem('ps_compare')});await p.reload();await p.waitForTimeout(200);return p}
const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(300)};
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 const codes=await p.evaluate(()=>Object.keys(CO).filter(c=>CO[c].price>0).sort((a,b)=>(CO[b].mcap||0)-(CO[a].mcap||0)).slice(0,5));
 await go(p,'compare');check(/at least two/.test(await p.innerText('#view')),'empty state');
 await p.fill('#cmp-add','NOTACODE');await p.click('#cmpForm button[type=submit]');await p.waitForTimeout(100);check(/not a DSE code/.test(await p.innerText('#cmp-msg')),'bad code accepted');
 await p.fill('#cmp-add',codes[0]);await p.click('#cmpForm button[type=submit]');await p.waitForTimeout(200);
 await p.fill('#cmp-add',codes[1].toLowerCase());await p.click('#cmpForm button[type=submit]');await p.waitForTimeout(300);
 out.hash=await p.evaluate(()=>location.hash);check(out.hash==='#compare-'+codes[0]+','+codes[1],'hash after adding');
 check(await p.$$eval('.cmp-tbl thead th',x=>x.length)===3,'two columns');
 // from a company page
 await go(p,'company-'+codes[2].toLowerCase());await p.waitForSelector(`[data-cmpadd="${codes[2]}"]`,{timeout:8000});await p.click(`[data-cmpadd="${codes[2]}"]`);await p.waitForTimeout(300);
 check(await p.evaluate(()=>location.hash)===`#compare-${codes[0]},${codes[1]},${codes[2]}`,'company page Compare button');
 // best value marks
 const marks=await p.evaluate(()=>{const r=[...document.querySelectorAll('.cmp-tbl tbody tr')].find(tr=>/^P\/E$/.test(tr.querySelector('th').innerText.trim()));if(!r)return null;
  const v=[...r.querySelectorAll('td')].map(td=>({n:parseFloat(td.innerText.replace(/,/g,'')),best:td.classList.contains('cmp-best')}));return v});
 out.pe=marks;if(marks){const nums=marks.filter(x=>Number.isFinite(x.n));if(nums.length>=2){const min=Math.min(...nums.map(x=>x.n));check(marks.filter(x=>x.best).every(x=>x.n===min)&&marks.some(x=>x.best),'lowest P/E not marked')}}
 out.summary=(await p.innerText('#view')).includes('At a glance');
 if(await p.evaluate(()=>!!(LIVE&&Object.keys(LIVE.dse||{}).length>50))){await p.waitForFunction(()=>{const e=document.querySelector('#cmpChart');return e&&!/Loading/.test(e.innerText)},{timeout:10000}).catch(()=>{});
  out.chart=await p.$$eval('#cmpChart path',x=>x.length);check(out.chart===3,'chart lines')}
 // limit and remove
 await p.click(`[data-cmpadd]:not([data-cmpadd="${codes[0]}"])`).catch(()=>{});await p.waitForTimeout(200);
 await p.evaluate(c=>cmpAdd(c),codes[4]);await p.waitForTimeout(200);check(await p.evaluate(()=>cmpList().length)<=4,'more than four');
 await p.click(`[data-cmprm="${codes[0]}"]`);await p.waitForTimeout(200);check(!(await p.evaluate(()=>cmpList())).includes(codes[0]),'remove');
 // shared link restores the set in a fresh browser
 const p2=await page(b);await go(p2,`compare-${codes[3].toLowerCase()},${codes[1]},JUNK`);out.shared=await p2.evaluate(()=>cmpList());check(out.shared.join()===[codes[3],codes[1]].join(),'shared link');
 // screener button
 await go(p2,'screener');await p2.click('#sc-body [data-cmpadd]');await p2.waitForTimeout(300);check(/#compare-/.test(await p2.evaluate(()=>location.hash)),'screener Compare button');
 // phone and Bangla
 const ph=await page(b,360);await ph.evaluate(c=>{S.compare=c;S.lang='bn';save()},codes.slice(0,4));await go(ph,'compare');await ph.evaluate(()=>render(true));await ph.waitForTimeout(400);
 check(!(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1)),'compare wider than a phone');
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
