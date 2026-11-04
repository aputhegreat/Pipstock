// Premium activation codes on the live site: the preview switch is gone, Premium needs a code signed
// by the owner's key (or the trial). A code made by engine/tools/license.py (Python + openssl) must
// pass the page's WebCrypto check; changed, foreign and expired codes must not. Uses a throwaway key.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');const crypto=require('crypto');const {execFileSync}=require('child_process');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
const kp=()=>{const {privateKey,publicKey}=crypto.generateKeyPairSync('ec',{namedCurve:'P-256'});return{priv:privateKey.export({type:'pkcs8',format:'der'}).toString('base64'),pub:publicKey.export({type:'spki',format:'der'}).toString('base64'),key:privateKey}};
const K=kp(),K2=kp();
const issue=(k,plan,days)=>execFileSync('python3',[path.join(__dirname,'..','..','engine','tools','license.py'),'issue','--plan',plan].concat(days?['--days',String(days)]:[]),{env:{...process.env,PIPSTOCK_LICENSE_KEY:k.priv}}).toString().trim();
const b64u=b=>Buffer.from(b).toString('base64url');
const nodeCode=(k,payload)=>{const body='PS1.'+b64u(JSON.stringify(payload));return body+'.'+b64u(crypto.sign('sha256',Buffer.from(body),{key:k.key,dsaEncoding:'ieee-p1363'}))};
async function page(b){const p=await b.newPage({viewport:{width:1280,height:900}});p.on('pageerror',e=>errs.push(e.message));
 // localhost is a secure context, so WebCrypto is available as on https://pipstock.pages.dev
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='localhost:8799')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://localhost:8799/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(300);return p}
const live=pub=>`PREVIEW=false;LIC.pub=${JSON.stringify(pub)};`;
(async()=>{const b=await chromium.launch();const p=await page(b);
 const real=await p.evaluate(()=>LIC.pub);check(/^MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE[A-Za-z0-9+/]{86}==$/.test(real),'site holds a P-256 public key');
 // live site: no preview switch; an old "premium" setting without a code is not Premium
 await p.evaluate(live(K.pub)+"S.plan='premium';S.paid=true;S.trialEnd=null;S.license=null;save();location.hash='plans';render()");await p.waitForTimeout(200);
 let st=await p.evaluate(()=>({pro:isPro(),top:document.querySelector('.top .plan-seg').hidden,rail:!!document.querySelector('.rail-plan')}));
 check(!st.pro&&st.top&&!st.rail,'no preview switch and no free Premium: '+JSON.stringify(st));
 await p.evaluate(()=>document.querySelector('#plan-pro').click());check(!(await p.evaluate(()=>isPro())),'hidden switch does nothing');
 // wrong codes
 const good=issue(K,'year');const [h,body,sig]=good.split('.');
 const pl=JSON.parse(Buffer.from(body,'base64url'));const forged=h+'.'+b64u(JSON.stringify({...pl,exp:pl.exp+9e7}))+'.'+sig;
 for(const [c,why] of [[forged,'changed payload'],[issue(K2,'year'),'other key'],['PS1.abc.def','junk'],[nodeCode(K,{p:'year',iat:1,exp:2,id:'x'}),'expired']]){
  await p.fill('#lic-code',c);await p.click('#licForm button');await p.waitForTimeout(300);
  const r=await p.evaluate(()=>({pro:isPro(),msg:$('#licMsg').textContent}));check(!r.pro&&(why==='expired'?/expired/.test(r.msg):/not valid/.test(r.msg)),why+': '+JSON.stringify(r))}
 // a real code from the Python tool works
 await p.fill('#lic-code',' '+good+'\n');await p.click('#licForm button');await p.waitForTimeout(400);
 st=await p.evaluate(()=>({pro:isPro(),lic:S.license&&S.license.p,t:$('main').innerText}));
 check(st.pro&&st.lic==='year'&&/Premium is on until/.test(st.t),'Python-made code accepted: '+JSON.stringify({pro:st.pro,lic:st.lic}));
 // a shorter code does not replace a longer one
 await p.fill('#lic-code',issue(K,'month'));await p.click('#licForm button');await p.waitForTimeout(300);
 check(await p.evaluate(()=>S.license.p==='year'&&/later date/.test($('#licMsg').textContent)),'longer code kept');
 // not in backups or synced data
 check(await p.evaluate(()=>!('ps_license' in syncData())&&PLAN_KEYS.includes('ps_license')),'code stays on the device');
 // the stored code is checked again at start: an edited expiry date is thrown out, an untouched one kept
 st=await p.evaluate(async()=>{const keep=JSON.stringify(S.license);await licRecheck();const kept=!!S.license;
  S.license={...JSON.parse(keep),exp:JSON.parse(keep).exp+86400*900};save();await licRecheck();const cut=S.license===null;
  S.license=JSON.parse(keep);S.license.p='student';await licRecheck();return{kept,cut,plan:S.license===null}});
 check(st.kept&&st.cut&&st.plan,'stored code re-checked: '+JSON.stringify(st));
 // and on a real start the page runs that check by itself
 await p.reload();await p.waitForTimeout(800);check(await p.evaluate(()=>S.license===null),'re-check runs at start (the throwaway-key code fails against the real key)');
 // expiry: a code that ran out stops Premium and says so
 const old=nodeCode(K,{p:'month',iat:Math.floor(Date.now()/1000)-40*86400,exp:Math.floor(Date.now()/1000)-86400,id:'old'});
 await p.evaluate(live(K.pub)+`S.license={code:${JSON.stringify(old)},p:'month',exp:Math.floor(Date.now()/1000)-86400,iat:0};S.plan='premium';S.paid=true;save();location.hash='plans';render()`);await p.waitForTimeout(200);
 st=await p.evaluate(()=>({pro:isPro(),t:$('main').innerText}));check(!st.pro&&/Your Premium ended on/.test(st.t),'expired code: '+st.pro);
 // the 7-day trial still works on the live site
 await p.evaluate(()=>{S.license=null;S.plan='free';S.paid=false;S.trialEnd=null;save();render()});await p.click('[data-trial]');await p.waitForTimeout(200);
 check(await p.evaluate(()=>isPro()&&S.trialEnd>Date.now()),'trial on');
 // Bangla
 await p.evaluate(()=>{S.lang='bn';save();render()});await p.waitForTimeout(200);check(/অ্যাক্টিভেশন কোড আছে/.test(await p.innerText('main')),'Bangla code box');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
