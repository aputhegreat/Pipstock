// Cloud sync: the real server code (functions/api/sync) runs here with an in-memory KV. Two
// browsers create an account, sync a change, resolve a conflict; the server never holds readable
// data; wrong passwords are refused and lock the account after 10 tries; limits hold.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');const os=require('os');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
class KV{constructor(){this.m=new Map()}async get(k){const v=this.m.get(k);return v&&(!v.e||v.e>Date.now())?v.v:null}async put(k,v,o){this.m.set(k,{v:String(v),e:o&&o.expirationTtl?Date.now()+o.expirationTtl*1000:0})}async delete(k){this.m.delete(k)}}
(async()=>{const src=fs.readFileSync(path.join(__dirname,'..','functions','api','sync','[action].js'),'utf8');const tmp=path.join(os.tmpdir(),'pipstock-sync-fn.mjs');fs.writeFileSync(tmp,src);
 const {onRequest}=await import(tmp);const kv=new KV();let ipN=0;await kv.put('p:rahim.test',JSON.stringify({p:'year',exp:Math.floor(Date.now()/1000)+86400*30}));
 const call=async(action,body,ip)=>{const r=await onRequest({request:new Request('http://localhost/api/sync/'+action,{method:body?'POST':'GET',headers:{'content-type':'application/json','cf-connecting-ip':ip||'1.1.1.1'},body:body?JSON.stringify(body):undefined}),env:{SYNC:kv},params:{action}});return {status:r.status,j:await r.json()}};
 // server rules on their own
 const k='a'.repeat(64),bad='b'.repeat(64);
 check((await call('register',{user:'unit_user',authKey:k})).status===200,'register');check((await call('register',{user:'unit_user',authKey:k})).status===409,'duplicate name');
 check((await call('register',{user:'x',authKey:k})).status===400,'short username');check((await call('push',{user:'unit_user',authKey:k,blob:'x'.repeat(1000001),base:0})).status>=400,'size limit');
 // an unknown username gets exactly the same answer as a wrong password
 const u1=await call('pull',{user:'nobody_here',authKey:bad},'4.4.4.4'),u2=await call('pull',{user:'unit_user',authKey:bad},'4.4.4.5');check(u1.status===401&&u2.status===401&&JSON.stringify(u1.j)===JSON.stringify(u2.j),'usernames can be found out: '+JSON.stringify([u1,u2]));
 // 10 wrong passwords lock that network only; the owner elsewhere still gets in
 for(let i=0;i<10;i++)await call('pull',{user:'unit_user',authKey:bad},'2.2.2.'+i);check((await call('pull',{user:'unit_user',authKey:bad},'2.2.2.98')).status===429,'lockout after wrong passwords');check((await call('pull',{user:'unit_user',authKey:k},'2.2.2.99')).status===200,'a neighbour on the same network can lock the owner out');
 check((await call('pull',{user:'unit_user',authKey:k},'3.3.3.3')).status===200,'a stranger can lock the owner out');
 // 50 wrong guesses from many networks stop guessing everywhere, but the right password still works
 for(let i=0;i<50;i++)await call('pull',{user:'unit_user',authKey:bad},'6.6.'+(i%5)+'.'+i);check((await call('pull',{user:'unit_user',authKey:bad},'7.7.7.7')).status===429,'guessing not stopped');check((await call('pull',{user:'unit_user',authKey:k},'7.7.7.8')).status===200,'owner locked out by strangers');
 // a flood of refused requests stops writing to KV
 let puts=0;const put0=kv.put.bind(kv);kv.put=async(...a)=>{puts++;return put0(...a)};for(let i=0;i<200;i++)await call('pull',{user:'unit_user',authKey:k},'8.8.8.8');kv.put=put0;check(puts<=122,'KV writes not capped under a flood: '+puts);
 for(let i=0;i<3;i++)await call('register',{user:'many'+i,authKey:k},'9.9.9.9');check((await call('register',{user:'many9',authKey:k},'9.9.9.9')).status===429,'new accounts per IP');
 const b=await chromium.launch();
 async function device(){const ctx=await b.newContext();const p=await ctx.newPage({viewport:{width:1280,height:900}});await p.addInitScript(()=>{try{if(!localStorage.getItem('ps_plan'))localStorage.setItem('ps_plan','"premium"')}catch(e){}});  // sync is a Premium feature
p.on('pageerror',e=>errs.push(e.message));
  await p.route('**/*',async r=>{const u=new URL(r.request().url());if(u.hostname!=='localhost')return r.abort();
   if(u.pathname.startsWith('/api/sync/')){const action=u.pathname.split('/').pop();const body=r.request().postData();const res=await onRequest({request:new Request(u.href,{method:r.request().method(),headers:{'content-type':'application/json','cf-connecting-ip':'5.5.5.'+(ipN++%200)},body:body||undefined}),env:{SYNC:kv},params:{action}});return r.fulfill({status:res.status,body:await res.text(),contentType:'application/json'})}
   const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
  await p.goto('http://localhost/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(400);return p}
 const A=await device(),B=await device(),out={};const code=await A.evaluate(()=>Object.keys(CO).find(c=>CO[c].price>0));
 const goProfile=async p=>{await p.evaluate(()=>{location.hash='profile'});await p.waitForTimeout(400)};
 await goProfile(A);check(await A.$('[data-syncin]')&&await A.$('[data-acctmode="new"]'),'sign-in form');
 await A.click('[data-acctmode="new"]');await A.waitForTimeout(200);await A.fill('#sy-user','rahim.test');await A.fill('#sy-pw','short');await A.fill('#sy-pw2','short');await A.click('[data-syncnew]');await A.waitForTimeout(200);check(/at least 10/.test(await A.innerText('#syncStatus')),'short password accepted');
 await A.evaluate(c=>{S.portfolio=[{code:c,qty:10,cost:20}];save()},code);
 await A.fill('#sy-pw','correct horse 12');await A.fill('#sy-pw2','correct horse 1');await A.click('[data-syncnew]');await A.waitForTimeout(200);check(/not the same/.test(await A.innerText('#syncStatus')),'mismatched passwords accepted');
 await A.fill('#sy-pw2','correct horse 12');await A.click('[data-syncnew]');await A.waitForFunction(()=>!!localStorage.getItem('ps_sync'),{timeout:20000});await A.waitForTimeout(1500);
 out.blob=kv.m.get('b:rahim.test');let blobOk=false;try{const o=JSON.parse(out.blob.v);const raw=Buffer.from(o.ct,'base64').toString('latin1');blobOk=Object.keys(o).sort().join()==='ct,iv,v'&&!raw.includes('ps_portfolio')&&!raw.includes('"'+code+'"')&&raw.length>20}catch(e){}
 check(blobOk,'server holds readable data');check([...kv.m.keys()].every(k=>!/correct horse/.test(k)),'password stored');
 // device B signs in and gets A's data
 await goProfile(B);await B.fill('#sy-user','rahim.test');await B.fill('#sy-pw','wrong password 1');await B.click('[data-syncin]');await B.waitForTimeout(3000);check(/Wrong username or password/.test(await B.innerText('#syncStatus')),'wrong password not refused');
 await B.fill('#sy-pw','correct horse 12');await B.click('[data-syncin]');await B.waitForTimeout(5000);
 out.B=await B.evaluate(()=>S.portfolio.map(h=>[h.code,h.qty]));check(JSON.stringify(out.B)===JSON.stringify([[code,10]]),'device B did not get the data');
 // B changes -> A picks it up when it opens again
 await B.evaluate(()=>{S.portfolio[0].qty=55;save()});await B.waitForTimeout(4500);
 await A.reload();await A.waitForTimeout(5000);out.A=await A.evaluate(()=>S.portfolio[0]&&S.portfolio[0].qty);check(out.A===55,'device A did not get B\'s change');
 // conflict: both change offline-ish, B pushes first, A then sees the choice
 await B.evaluate(()=>{S.portfolio[0].qty=77;save()});await B.waitForTimeout(4500);
 await A.evaluate(()=>{clearTimeout(SYNC_T);localStorage.setItem('ps_portfolio',JSON.stringify([{code:S.portfolio[0].code,qty:66,cost:20}]))});await A.evaluate(()=>syncPull());await A.waitForTimeout(3000);
 check(await A.$('[data-synckeep="cloud"]'),'no conflict choice');if(await A.$('[data-synckeep="cloud"]')){await A.click('[data-synckeep="cloud"]');await A.waitForTimeout(4000);out.conflict=await A.evaluate(()=>S.portfolio[0].qty);check(out.conflict===77,'cloud copy not used')}
 // sign out keeps local data
 await goProfile(A);await A.click('[data-syncout]');await A.waitForTimeout(300);check(await A.evaluate(()=>!localStorage.getItem('ps_sync')&&S.portfolio.length===1),'sign out');
 console.log(JSON.stringify({B:out.B,A:out.A,conflict:out.conflict}));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.stack||e)]));process.exit(1)});
