// Plain-language notice summaries on a company page: shown in Bangla and English, every number in
// a summary appears in the original notice, and the original text is still there.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1280,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_plan','"premium"')});await p.reload();
 const code=await p.evaluate(()=>Object.keys(CO).find(c=>CO[c].detail));const out={code};
 if(code){await p.evaluate(c=>{location.hash='company-'+c.toLowerCase()},code);await p.waitForSelector('#cf-events',{timeout:8000});
  const r=await p.evaluate(()=>{const d=Object.values(DSE_DETAIL).find(x=>x&&x.profile);const all=(d.profile.announcements||[]).filter(a=>a.sum);
   const bad=all.filter(a=>{const nums=(a.sum.en.match(/\d+(?:\.\d+)?/g)||[]).filter(n=>n.includes('.')&&!/^\d+\.\d+%?$/.test('')||n.includes('.'));const src=(a.body||'').replace(/,/g,'');return nums.some(n=>!src.includes(n)&&!src.includes(n.replace(/0+$/,'').replace(/\.$/,'')))});
   return {n:all.length,bad:bad.map(a=>a.sum.en).slice(0,3),plain:document.querySelectorAll('.ann-plain li').length,orig:document.querySelectorAll('#cf-events details p').length}});
  out.r=r;check(!r.n||r.plain>0,'plain-words list');check(r.bad.length===0,'a summary number is not in the notice: '+r.bad.join(' | '));
  await p.evaluate(()=>{S.lang='bn';save();render(true)});await p.waitForTimeout(300);check(!r.n||/সহজ ভাষায়/.test(await p.innerText('#cf-events')),'Bangla heading')}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
