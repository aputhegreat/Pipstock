// Backup and restore: a plain and an encrypted backup round-trip into a fresh browser; the
// encrypted file does not contain the data in readable form; a wrong password is refused; files
// that are not Pipstock backups are refused and change nothing.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(ctx){const p=await ctx.newPage({viewport:{width:1280,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.hostname!=='localhost')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://localhost/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(200);return p}
async function backup(p,pw){await p.evaluate(()=>{location.hash='profile'});await p.waitForTimeout(250);await p.fill('#bk-pw',pw||'');const dl=p.waitForEvent('download',{timeout:15000});await p.click('[data-bksave]');let d;try{d=await dl}catch(e){throw new Error('no download; message: '+await p.evaluate(()=>(document.querySelector('#bk-msg')||{}).textContent))}return fs.readFileSync(await d.path(),'utf8')}
async function restore(p,txt,pw){const f='/tmp/pipstock-bk-test.json';fs.writeFileSync(f,txt);await p.evaluate(()=>{location.hash='profile'});await p.waitForTimeout(250);await p.fill('#bk-pw',pw||'');await p.setInputFiles('#bk-file',f);await p.waitForTimeout(1500)}
(async()=>{const b=await chromium.launch();const out={};
 const c1=await b.newContext({acceptDownloads:true});const p1=await page(c1);
 const code=await p1.evaluate(()=>Object.keys(CO).find(c=>CO[c].price>0));
 await p1.evaluate(c=>{S.portfolio=[{code:c,qty:123,cost:45.6}];S.watch=[c];S.alerts={[c]:{above:999,below:null,move:null,news:false,sig:false}};save()},code);
 const plain=await backup(p1,'');const enc=await backup(p1,'secret-pass-1');
 check(JSON.parse(plain).data&&plain.includes('45.6'),'plain backup content');check(!enc.includes('45.6')&&!enc.includes('"'+code+'"')&&JSON.parse(enc).enc,'encrypted backup leaks data');
 // fresh browser: restore plain
 const c2=await b.newContext({acceptDownloads:true});const p2=await page(c2);await restore(p2,plain,'');
 check(await p2.$('[data-bkok]'),'restore confirmation');await p2.click('[data-bkok]');await p2.waitForTimeout(1500);
 out.plain=await p2.evaluate(()=>S.portfolio.map(h=>[h.code,h.qty,h.cost]));check(JSON.stringify(out.plain)===JSON.stringify([[code,123,45.6]]),'plain restore');
 // fresh browser: encrypted with wrong then right password
 const c3=await b.newContext({acceptDownloads:true});const p3=await page(c3);await restore(p3,enc,'wrong-password');
 check(/Wrong password/.test(await p3.innerText('#bk-msg')),'wrong password not refused');check(!(await p3.$('[data-bkok]')),'wrong password opened the backup');
 await restore(p3,enc,'secret-pass-1');await p3.click('[data-bkok]');await p3.waitForTimeout(1500);
 out.enc=await p3.evaluate(()=>({p:S.portfolio.length,w:S.watch,a:Object.keys(S.alerts)}));check(out.enc.p===1&&out.enc.w.includes(code)&&out.enc.a.includes(code),'encrypted restore');
 // junk files
 for(const junk of ['{"hello":1}','not json at all',JSON.stringify({app:'pipstock',v:1,data:{evil:'x',ps_watch:'not json'}})]){await restore(p3,junk,'');const pending=await p3.$('[data-bkok]');if(pending){await p3.click('[data-bkok]');await p3.waitForTimeout(1500)}}
 check(await p3.evaluate(()=>S.portfolio.length===1)&&!(await p3.evaluate(()=>localStorage.getItem('evil'))),'junk file handling');
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
