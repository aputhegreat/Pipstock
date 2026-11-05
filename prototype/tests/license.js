// Premium codes tied to an account. The real server code (functions/api/sync: license, plan) runs
// here with an in-memory KV and a throwaway key; codes are made by engine/tools/license.py.
// Checks: no preview switch on the live site; a code needs a signed-in account; it works for that
// account on every device and for nobody else; renewals add up; edits on the device do not count.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');const os=require('os');const crypto=require('crypto');const {execFileSync}=require('child_process');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
class KV{constructor(){this.m=new Map()}async get(k){const v=this.m.get(k);return v&&(!v.e||v.e>Date.now())?v.v:null}async put(k,v,o){this.m.set(k,{v:String(v),e:o&&o.expirationTtl?Date.now()+o.expirationTtl*1000:0})}async delete(k){this.m.delete(k)}}
const kp=()=>{const {privateKey,publicKey}=crypto.generateKeyPairSync('ec',{namedCurve:'P-256'});return{priv:privateKey.export({type:'pkcs8',format:'der'}).toString('base64'),pub:publicKey.export({type:'spki',format:'der'}).toString('base64'),key:privateKey}};
const K=kp(),K2=kp();
const issue=(k,plan,days)=>execFileSync('python3',[path.join(__dirname,'..','..','engine','tools','license.py'),'issue','--plan',plan].concat(days?['--days',String(days)]:[]),{env:{...process.env,PIPSTOCK_LICENSE_KEY:k.priv}}).toString().trim();
const b64u=b=>Buffer.from(b).toString('base64url');
const nodeCode=(k,payload)=>{const body='PS1.'+b64u(JSON.stringify(payload));return body+'.'+b64u(crypto.sign('sha256',Buffer.from(body),{key:k.key,dsaEncoding:'ieee-p1363'}))};
const now=()=>Math.floor(Date.now()/1000);
(async()=>{const src=fs.readFileSync(path.join(__dirname,'..','functions','api','sync','[action].js'),'utf8');const tmp=path.join(os.tmpdir(),'pipstock-license-fn.mjs');fs.writeFileSync(tmp,src);
 const {onRequest}=await import(tmp);const kv=new KV();const env={SYNC:kv,LICENSE_PUB:K.pub};
 const call=async(action,body,ip='1.1.1.1')=>{const r=await onRequest({request:new Request('http://localhost/api/sync/'+action,{method:'POST',headers:{'content-type':'application/json','cf-connecting-ip':ip},body:JSON.stringify(body)}),env,params:{action}});return{status:r.status,j:await r.json()}};
 // the site and the server hold the same public key
 const pageKey=/const LIC=\{pub:'([^']+)'\}/.exec(fs.readFileSync(path.join(root,'index.html'),'utf8'));const fnKey=/const LICENSE_PUB = "([^"]+)"/.exec(src);
 check(pageKey&&fnKey&&pageKey[1]===fnKey[1]&&/^MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE/.test(fnKey[1]),'page and server public keys match');
 // accounts
 const acct=n=>({user:n,ak:crypto.createHash('sha256').update(n).digest('hex'),ek:crypto.randomBytes(32).toString('base64')});
 const A=acct('alice_buyer'),B=acct('bob_other');for(const a of [A,B])check((await call('register',{user:a.user,authKey:a.ak},'5.5.5.'+a.user.length)).status===200,'register '+a.user);
 // server rules on their own
 const y=issue(K,'year');const [h,body,sig]=y.split('.');const pl=JSON.parse(Buffer.from(body,'base64url'));
 const forged=h+'.'+b64u(JSON.stringify({...pl,exp:pl.exp+9e7}))+'.'+sig;
 check((await call('license',{user:A.user,authKey:A.ak,code:forged})).status===400,'server refuses a changed code');
 check((await call('license',{user:A.user,authKey:A.ak,code:issue(K2,'year')})).status===400,'server refuses another key');
 check((await call('license',{user:A.user,authKey:A.ak,code:nodeCode(K,{p:'year',iat:1,exp:2,id:'00000000'})})).status===410,'server refuses an expired code');
 check((await call('license',{user:A.user,authKey:'c'.repeat(64),code:y})).status===401,'server needs the password');
 check((await call('plan',{user:A.user,authKey:A.ak})).j.plan===null,'no plan before a code');
 const b=await chromium.launch();
 async function device(a){const ctx=await b.newContext();const p=await ctx.newPage({viewport:{width:1280,height:900}});p.on('pageerror',e=>errs.push(e.message));
  // localhost is a secure context (WebCrypto works) like https://pipstock.pages.dev; PREVIEW is turned off before the page starts
  await p.addInitScript(()=>{Object.defineProperty(window,'__live',{value:true})});
  await p.route('**/*',async r=>{const u=new URL(r.request().url());if(u.hostname!=='localhost')return r.abort();
   if(u.pathname.startsWith('/api/sync/')){const action=u.pathname.split('/').pop();const res=await onRequest({request:new Request(u.href,{method:r.request().method(),headers:{'content-type':'application/json','cf-connecting-ip':'7.7.7.7'},body:r.request().method()==='POST'?r.request().postData():undefined}),env,params:{action}});return r.fulfill({status:res.status,body:await res.text(),contentType:'application/json'})}
   const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});
   let bodyOut=fs.readFileSync(file);if(f==='/index.html')bodyOut=bodyOut.toString().replace(/let PREVIEW=[^;]+;/,'let PREVIEW=false;').replace(/const LIC=\{pub:'[^']+'\}/,`const LIC={pub:'${K.pub}'}`);
   r.fulfill({body:bodyOut,contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
  await p.goto('http://localhost/');await p.evaluate(a=>{localStorage.setItem('ps_consent','false');if(a)localStorage.setItem('ps_sync',JSON.stringify({user:a.user,ek:a.ek,ak:a.ak}))},a);await p.reload();await p.waitForTimeout(500);return p}
 const redeem=async(p,code)=>{await p.evaluate(()=>{location.hash='plans'});await p.waitForTimeout(200);await p.fill('#lic-code',code);await p.click('#licForm button');await p.waitForTimeout(500);return p.evaluate(()=>({pro:isPro(),msg:$('#licMsg')?$('#licMsg').textContent:'',lic:S.license}))};
 // 1. live site: no preview switch, and an old "premium" setting is not Premium
 let p=await device(null);
 let st=await p.evaluate(()=>{S.plan='premium';S.paid=true;S.trialEnd=null;save();location.hash='plans';render();return{pro:isPro(),top:document.querySelector('.top .plan-seg').hidden,rail:!!document.querySelector('.rail-plan')}});
 check(!st.pro&&st.top&&!st.rail,'no preview switch, no free Premium: '+JSON.stringify(st));
 // 2. a code needs an account
 st=await redeem(p,y);check(!st.pro&&/sign in/i.test(st.msg),'asks to sign in first: '+st.msg);
 st=await redeem(p,forged);check(!st.pro&&/not valid/.test(st.msg),'changed code refused in the page');
 // 2b. a free visitor makes an account right on the Plans page, then enters a code (the path a real buyer takes)
 const pushes=[];const pc=await device(null);pc.on('request',r=>{if(/\/api\/sync\/push/.test(r.url()))pushes.push(r.url())});
 await pc.evaluate(()=>{location.hash='plans'});await pc.waitForTimeout(300);
 check(await pc.$('#planAcct [data-acctmode="new"]'),'plans page offers sign-in to a free visitor');
 await pc.click('#planAcct [data-acctmode="new"]');await pc.waitForTimeout(200);
 await pc.fill('#sy-user','carol_new');await pc.fill('#sy-pw','long enough pw 1');await pc.fill('#sy-pw2','long enough pw 1');await pc.press('#sy-pw2','Enter');
 await pc.waitForFunction(()=>!!localStorage.getItem('ps_sync'),{timeout:20000});await pc.waitForTimeout(600);
 check(await pc.evaluate(()=>!document.querySelector('#planAcct')&&!isPro()),'signed in, still Free, account box gone');
 await pc.evaluate(()=>{S.watch=(S.watch||[]).concat(['BTCUSD']);save()});await pc.waitForTimeout(3800);   // a change that would start a sync for Premium
 check(pushes.length===0,'a Free account does not upload data: '+pushes.length);
 const cc=issue(K,'month');await pc.fill('#lic-code',cc);await pc.click('#licForm button');await pc.waitForTimeout(600);
 check(await pc.evaluate(()=>isPro()&&S.license.user==='carol_new'),'free visitor got Premium with a code');
 await pc.evaluate(()=>{location.hash='profile'});await pc.waitForTimeout(300);const prof=await pc.innerText('#syncCard');
 check(/carol_new/.test(prof)&&/Premium until/.test(prof),'profile shows the account and the plan: '+prof.slice(0,120));
 // 3. Alice, signed in, enters the code
 const pa=await device(A);st=await redeem(pa,' '+y+'\n');
 check(st.pro&&st.lic&&st.lic.p==='year'&&st.lic.user===A.user&&Math.abs(st.lic.exp-(now()+366*86400))<120,'code accepted for the signed-in account: '+JSON.stringify(st));
 check(/Premium is on until/.test(await pa.innerText('main')),'plans page says until when');
 const lic=JSON.parse(await kv.get('lic:'+pl.id));check(lic&&lic.user===A.user,'server ties the code to the account');
 // the same code again from the same account adds nothing
 const exp1=st.lic.exp;st=await redeem(pa,y);check(st.pro&&st.lic.exp===exp1,'same code twice adds nothing');
 // 4. Bob cannot use Alice's code
 const pb=await device(B);st=await redeem(pb,y);check(!st.pro&&/already used by another account/.test(st.msg),'shared code refused: '+st.msg);
 // 5. Alice's second phone: signs in and gets Premium from the server, without the code
 const pa2=await device(A);check(await pa2.evaluate(()=>isPro()&&S.license.user==='alice_buyer'),'Premium follows the account to another device');
 // 6. an early renewal adds the full length to the time left
 st=await redeem(pa,issue(K,'month'));check(st.pro&&st.lic.exp===exp1+31*86400,'renewal adds up: '+(st.lic&&st.lic.exp-exp1));
 const exp2=st.lic.exp;
 // 7. edits on the device do not count: the server's answer replaces them at the next start
 await pb.evaluate(()=>{localStorage.setItem('ps_license',JSON.stringify({p:'year',exp:Math.floor(Date.now()/1000)+9e6,user:'bob_other'}));localStorage.setItem('ps_plan','"premium"');localStorage.setItem('ps_paid','true')});
 await pb.reload();await pb.waitForTimeout(800);check(await pb.evaluate(()=>!isPro()&&S.license===null),'a made-up Premium is removed at start');
 await pa.evaluate(()=>{const l=JSON.parse(localStorage.getItem('ps_license'));l.exp+=9e6;localStorage.setItem('ps_license',JSON.stringify(l))});
 await pa.reload();await pa.waitForTimeout(800);check(await pa.evaluate(e=>S.license&&S.license.exp===e,exp2),'an edited date is put back to the server date');
 // a Premium record for one account does not work when another account is signed in on that device
 await pa.evaluate(b=>{localStorage.setItem('ps_sync',JSON.stringify(b))},{user:B.user,ek:B.ek,ak:B.ak});await pa.reload();await pa.waitForTimeout(800);
 check(await pa.evaluate(()=>!isPro()),'signed in as someone else: no Premium');
 // signed out: no Premium
 await pa2.evaluate(()=>{localStorage.removeItem('ps_sync')});await pa2.reload();await pa2.waitForTimeout(500);check(await pa2.evaluate(()=>!isPro()),'signed out: no Premium');
 // 8. the code stays used even if Alice deletes her account
 check((await call('delete',{user:A.user,authKey:A.ak})).status===200,'delete account');
 check((await call('license',{user:B.user,authKey:B.ak,code:y})).status===409,'code still used after the account is deleted');
 // 9. the trial still works on the live site, and the plan check is not in backups or synced data
 const pt=await device(null);await pt.evaluate(()=>{location.hash='plans'});await pt.waitForTimeout(200);await pt.click('[data-trial]');await pt.waitForTimeout(200);
 check(await pt.evaluate(()=>isPro()&&S.trialEnd>Date.now()&&!('ps_license' in syncData())&&PLAN_KEYS.includes('ps_license')),'trial on; Premium stays out of backups and sync');
 await pt.evaluate(()=>{S.lang='bn';save();location.hash='plans';render()});await pt.waitForTimeout(200);check(/অ্যাক্টিভেশন কোড আছে/.test(await pt.innerText('main')),'Bangla code box');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.stack||e)]));process.exit(1)});
