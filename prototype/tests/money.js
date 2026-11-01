// Money tools: savings comparison, tax estimate, goal planner and paper trading. Checks the
// arithmetic against hand calculations, saved inputs, order rules, phone width and Bangla.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))errs.push(m.text())});
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');['sv','tx','gl','paper'].forEach(k=>localStorage.removeItem('ps_'+k))});await p.reload();await p.waitForTimeout(200);return p}
const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(300)};
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 // savings
 await go(p,'savings');await p.fill('#sv-amt','400000');await p.fill('#sv-yrs','5');await p.fill('#sv-infl','8');await p.waitForTimeout(150);
 const sv=await p.evaluate(()=>{const r=svRows(SV);const g=id=>r.find(x=>x.id===id);return {bsp:g('bsp5'),cash:g('cash'),bond:g('bond'),n:document.querySelectorAll('#svOut tbody tr').length}});out.sv={bspNet:sv.bsp.net,bspEnd:sv.bsp.end,bond:sv.bond.gross};
 check(Math.abs(sv.bsp.net-11.83*0.95)<1e-6,'Sanchayapatra after 5% tax');check(Math.abs(sv.bsp.end-400000*(1+11.83*0.95/100*5))<1,'simple profit over 5 years');
 check(Math.abs(sv.cash.realEnd-400000/Math.pow(1.08,5))<1,'cash loses to inflation');check(sv.bond.gross>0.5&&sv.bond.gross<0.8,'prize bond expected yield');check(sv.n===8,'savings rows');
 await p.fill('#sv-amt','1000000');await p.waitForTimeout(100);check(await p.evaluate(()=>Math.abs(svRows(SV).find(x=>x.id==='bsp5').tax-10)<1e-9),'10% tax above ৳5 lakh');
 // tax: 9 lakh salary, 1.5 lakh investment: hand calculation
 await go(p,'tax');for(const [k,v] of Object.entries({salary:900000,biz:0,div:0,sp:0,fdr:0,cg:0,inv:150000,paid:0,free:400000}))await p.fill('#tx-'+k,String(v));await p.waitForTimeout(150);
 const tx=await p.evaluate(()=>{const t=taxOn(900000,400000).t;return {t,kv:document.querySelector('#txOut .kv').innerText}});
 // 500000 above the limit: 300000*10% + 200000*15% = 60000; rebate = min(15000, 27000, 750000) = 15000 -> 45000
 out.tax=tx.t;check(tx.t===60000,'slab tax');check(/45,000/.test(tx.kv),'tax after rebate');
 await p.fill('#tx-salary','300000');await p.waitForTimeout(100);check(/৳0/.test(await p.innerText('#txOut .kv')),'below the limit pays nothing');
 // goal: no growth, no inflation, no step: monthly = goal / months
 await go(p,'goal');for(const [k,v] of Object.entries({goal:1200000,yrs:10,have:0,ret:0,infl:0,step:0}))await p.fill('#gl-'+k,String(v));await p.waitForTimeout(150);
 out.goal=await p.evaluate(()=>glPlan(GL).monthly);check(Math.abs(out.goal-10000)<1,'goal monthly saving');
 await p.click('[data-glex="800000,5"]');check(await p.inputValue('#gl-yrs')==='5','goal example');
 await p.reload();await go(p,'goal');check(await p.inputValue('#gl-goal')==='800000','goal inputs saved');
 // paper trading
 await go(p,'paper');const code=await p.evaluate(()=>Object.keys(CO).find(c=>CO[c].price>20&&CO[c].price<500&&!(CO[c].sh&&(CO[c].sh.r||[]).includes('suspended_merger'))));
 await p.fill('#pt-code',code);await p.fill('#pt-qty','100');await p.click('#ptForm button[type=submit]');await p.waitForTimeout(150);
 let st=await p.evaluate(c=>({cash:S.paper.cash,q:S.paper.pos[c]&&S.paper.pos[c].qty,price:CO[c].price,fee:dseFee()}),code);
 check(st.q===100&&Math.abs(st.cash-(1000000-100*st.price*(1+st.fee/100)))<0.01,'buy cost with fee');
 await p.fill('#pt-code',code);await p.fill('#pt-qty','500');await p.selectOption('#pt-side','sell');await p.click('#ptForm button[type=submit]');await p.waitForTimeout(100);
 check(/You hold 100/.test(await p.innerText('#pt-msg')),'cannot sell more than held');
 await p.fill('#pt-code',code);await p.fill('#pt-qty','99999999');await p.selectOption('#pt-side','buy');await p.click('#ptForm button[type=submit]');await p.waitForTimeout(100);
 check(/Not enough cash/.test(await p.innerText('#pt-msg')),'cannot overspend');
 await p.click(`[data-ptsellall="${code}"]`);await p.waitForTimeout(150);st=await p.evaluate(()=>({cash:S.paper.cash,n:Object.keys(S.paper.pos).length,h:S.paper.hist.length}));
 out.paper=st;check(st.n===0&&st.h===2&&st.cash<1000000&&st.cash>990000,'sell all returns cash less fees');
 await p.click('[data-ptreset]');await p.click('[data-ptresetok]');await p.waitForTimeout(100);check(await p.evaluate(()=>S.paper.cash===1000000&&!S.paper.hist.length),'start over');
 // phone + Bangla
 const ph=await page(b,360);for(const l of ['en','bn'])for(const h of ['savings','tax','goal','paper']){await ph.evaluate(l=>{S.lang=l;save()},l);await go(ph,h);await ph.evaluate(()=>render(true));await ph.waitForTimeout(150);
  if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l+':'+h)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
