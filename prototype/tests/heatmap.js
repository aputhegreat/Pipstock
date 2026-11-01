// Sector heatmap: tiles cover the box without overlap, areas follow size, the colour follows the
// sign of the change, drill-down to a sector and back, metric/size/Shariah switches, phone width.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))errs.push(m.text())});
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.removeItem('ps_hm')});await p.reload();await p.waitForTimeout(200);return p}
const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(400)};
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 // the layout itself: total area preserved, inside the box, no overlaps
 out.algo=await p.evaluate(()=>{const it=[50,30,10,5,3,1,1].map((v,i)=>({v,i}));const t=squarify(it,0,0,600,300);let area=0,inside=true,over=false;
  t.forEach(a=>{area+=a.w*a.h;if(a.x<-1e-6||a.y<-1e-6||a.x+a.w>600.001||a.y+a.h>300.001)inside=false});
  for(let i=0;i<t.length;i++)for(let j=i+1;j<t.length;j++){const a=t[i],c=t[j];if(a.x+1e-6<c.x+c.w&&c.x+1e-6<a.x+a.w&&a.y+1e-6<c.y+c.h&&c.y+1e-6<a.y+a.h)over=true}
  const ratio=t.find(a=>a.i===0).w*t.find(a=>a.i===0).h/(t.find(a=>a.i===1).w*t.find(a=>a.i===1).h);return {n:t.length,area:Math.round(area),inside,over,ratio:+ratio.toFixed(2)}});
 check(out.algo.n===7&&out.algo.area===180000&&out.algo.inside&&!out.algo.over&&Math.abs(out.algo.ratio-50/30)<0.01,'treemap layout');
 await go(p,'heatmap');const s1=await p.evaluate(()=>({tiles:document.querySelectorAll('#hmBox .hm-t').length,sectors:hmSectors().filter(s=>s.v>0).length,rows:document.querySelectorAll('#hmTbl tbody tr').length}));
 out.sectors=s1;check(s1.tiles>0&&s1.tiles===s1.sectors&&s1.rows===s1.sectors,'sector tiles');
 // colour follows sign
 const col=await p.evaluate(()=>[...document.querySelectorAll('#hmBox .hm-t')].map(t=>{const x=HM_TILES[+t.dataset.tip];return [x.c,t.style.background]}));
 check(col.every(([c,bg])=>c==null||(/surface-3/.test(bg)&&Math.abs(c)<0.05)||(c>0?/--up/.test(bg):/--down/.test(bg))),'tile colour does not follow the change');
 // drill down and back
 const sec=await p.evaluate(()=>hmSectors()[0].key);await p.click(`#hmBox [data-hmsec="${sec}"]`);await p.waitForTimeout(300);
 const s2=await p.evaluate(s=>({tiles:document.querySelectorAll('#hmBox .hm-t[data-go]').length,n:hmCompanies().filter(o=>(o.sector||'—')===s).length,crumb:document.querySelector('.hm-crumb').innerText}),sec);out.drill=s2;
 check(s2.tiles===s2.n&&s2.tiles>0,'company tiles');
 await p.click('#hmBox .hm-t[data-go]');await p.waitForTimeout(300);check(/#company-/.test(await p.evaluate(()=>location.hash)),'tile opens the company');
 await go(p,'heatmap');await p.click('.hm-crumb [data-hmsec=""]').catch(()=>{});await p.waitForTimeout(200);check(await p.evaluate(()=>HM.sec===null),'back to all sectors');
 // switches
 await p.click('[data-hm="m:y1"]');await p.click('[data-hm="size:turn"]');await p.waitForTimeout(200);check(await p.evaluate(()=>HM.m==='y1'&&HM.size==='turn'&&JSON.parse(localStorage.getItem('ps_hm')).m==='y1'),'switches saved');
 await p.check('#hm-sh');await p.waitForTimeout(200);out.sh=await p.evaluate(()=>hmCompanies().every(o=>o.sh&&o.sh.s==='pass'));check(out.sh,'Shariah filter');
 // tooltip
 await p.hover('#hmBox .hm-t');await p.waitForTimeout(100);check(!(await p.evaluate(()=>document.querySelector('#hmTip').hidden)),'tooltip');
 // phone and Bangla, dark
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save()},l);await go(ph,'heatmap');await ph.evaluate(()=>render(true));await ph.waitForTimeout(300);
  if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
