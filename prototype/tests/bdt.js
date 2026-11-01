// Gold and taka: BAJUS table and weight maths (1 bhori = 16 ana = 96 rati = 11.664 g), the world
// price conversion, the remittance calculator, and phone width.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))errs.push(m.text())});
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(200);return p}
const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(300)};
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 const has=await p.evaluate(()=>!!BDT());out.has=has;
 if(has){await go(p,'gold');const g=await p.evaluate(()=>({b22:LIVE.bdt.gold.bajus_per_bhori['22K'],w:goldIntl('22K'),x:INSTR.xauusd.price,u:usdBdt(),trad:goldIntl('traditional')}));
  check(Math.abs(g.w-g.x*g.u/31.1035*11.664*0.916)<0.01,'world price conversion');check(g.trad===null,'traditional gold has no world equivalent');
  await p.fill('#gw-bh','0');await p.fill('#gw-ana','8');await p.waitForTimeout(100);let v=await p.innerText('#gwOut');check(v.includes(f2(g.b22/2)),'half a bhori (8 ana) costs half: '+v);
  await p.fill('#gw-g','11.664');await p.waitForTimeout(100);v=await p.innerText('#gwOut');check(v.includes(f2(g.b22)),'11.664 g = 1 bhori');check(await p.inputValue('#gw-ana')==='0','grams clear bhori/ana/rati');
  // a newer price found in the news replaces the table value, marked as such
  await p.evaluate(()=>{LIVE.bdt.gold.from_news={ts:Math.floor(Date.now()/1000),per_bhori:{'22K':LIVE.bdt.gold.bajus_per_bhori['22K']+1000},title:'t',source:'s',url:'https://example.org'};render(true)});
  const nb=await p.evaluate(()=>({badge:/from news/.test(document.querySelector('#view tbody tr').innerText),row:document.querySelector('#view tbody tr').innerText}));
  check(nb.badge&&nb.row.includes(f2b(g.b22+1000)),'news price in the table');await p.evaluate(()=>{delete LIVE.bdt.gold.from_news;render(true)});
  await go(p,'fx');await p.selectOption('#fx-cur','SAR');await p.fill('#fx-amt','1000');await p.fill('#fx-inc','2.5');await p.waitForTimeout(100);
  const r=await p.evaluate(()=>LIVE.bdt.bdt.SAR);v=await p.innerText('#fxOut');check(v.includes(f2(1000*r))&&v.includes(f2(1000*r*1.025)),'remittance maths');out.sar=r;
  const usd=await p.evaluate(()=>LIVE.bdt.bdt.USD);check(usd>80&&usd<250,'USD/BDT plausible')}
 const ph=await page(b,360);for(const l of ['en','bn'])for(const h of ['gold','fx']){await ph.evaluate(l=>{S.lang=l;save()},l);await go(ph,h);await ph.evaluate(()=>render(true));await ph.waitForTimeout(150);if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l+':'+h)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
function f2b(n){return Number(n).toLocaleString('en-US',{maximumFractionDigits:0})}
function f2(n){return '৳'+Number(n).toLocaleString('en-US',{maximumFractionDigits:0,minimumFractionDigits:0})}
