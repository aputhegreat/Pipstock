// Voice button and microphone permission: the intro shows only before the first browser prompt,
// a granted permission starts listening at once (also after reload), a blocked one shows how to
// fix it, and the real browser recogniser fails gracefully when it cannot reach its service.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const src=process.env.LIVE_HTML||path.join(__dirname,'..','live','index.html');const html=fs.readFileSync(src,'utf8');
const FAKE=()=>{window.__starts=0;class R{start(){window.__starts++;window.__lang=this.lang;setTimeout(()=>{this.onstart&&this.onstart();const r=[{transcript:'জিপি'}];r.isFinal=true;this.onresult&&this.onresult({results:[r]});this.onend&&this.onend()},40)}abort(){}stop(){}}
 for(const n of ['SpeechRecognition','webkitSpeechRecognition'])Object.defineProperty(window,n,{value:R,configurable:true,writable:true})};
async function open(ctx,fake=true,init){const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));if(fake)await p.addInitScript(FAKE);if(init)await p.addInitScript(init);
 await p.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local'))return r.fulfill({body:html,contentType:'text/html; charset=utf-8'});return r.abort()});
 await p.goto('http://proto.local/');await p.evaluate(()=>localStorage.setItem('ps_consent','false'));await p.reload();await p.waitForTimeout(250);return {p,errs}}
const state=async p=>p.evaluate(()=>({modal:(document.querySelector('.vs-modal h2')||{}).textContent||null,intro:!!document.querySelector('[data-vstart]'),listening:!!document.querySelector('#vsStatus'),
  first:(document.querySelector('#vsResults a b')||{}).textContent||null,starts:window.__starts,status:(document.querySelector('#vsStatus')||{}).textContent||null}));
(async()=>{const b=await chromium.launch({args:['--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']});const out={};let fail=[];
 // 1) first visit, permission not decided yet
 const c1=await b.newContext();const {p:p1,errs:e1}=await open(c1);
 out.perm=await p1.evaluate(async()=>(await navigator.permissions.query({name:'microphone'})).state);
 await p1.click('#vsBtn');await p1.waitForTimeout(200);out.first=await state(p1);
 await p1.click('[data-vstart]');await p1.waitForTimeout(300);out.afterStart=await state(p1);
 await c1.grantPermissions(['microphone'],{origin:'http://proto.local'});        // the user chose "Allow on every visit"
 await p1.click('[data-close]');await p1.click('#vsBtn');await p1.waitForTimeout(300);out.second=await state(p1);
 await p1.reload();await p1.waitForTimeout(250);await p1.click('#vsBtn');await p1.waitForTimeout(300);out.afterReload=await state(p1);
 if(!out.first.intro)fail.push('no intro on first use');if(!out.afterStart.listening||out.afterStart.first!=='GP')fail.push('did not listen after Start');
 if(out.second.intro||out.second.first!=='GP')fail.push('asked again after permission was granted');if(out.afterReload.intro||out.afterReload.first!=='GP')fail.push('asked again after reload');
 // 2) permission already granted on the first click: no intro at all
 const c2=await b.newContext({permissions:['microphone']});const {p:p2,errs:e2}=await open(c2);await p2.click('#vsBtn');await p2.waitForTimeout(300);out.preGranted=await state(p2);
 if(out.preGranted.intro||out.preGranted.first!=='GP')fail.push('intro shown although permission was granted');
 for(let i=0;i<3;i++){await p2.click('[data-vagain]');await p2.waitForTimeout(150)}out.repeat=await state(p2);if(out.repeat.intro)fail.push('intro on repeat');
 // 3) blocked microphone: explains how to allow it, never loops
 const c3=await b.newContext();const {p:p3,errs:e3}=await open(c3,true,()=>{const q=navigator.permissions.query.bind(navigator.permissions);navigator.permissions.query=d=>d&&d.name==='microphone'?Promise.resolve({state:'denied'}):q(d)});
 await p3.click('#vsBtn');await p3.waitForTimeout(200);out.denied=await state(p3);if(!/blocked/i.test(out.denied.modal||''))fail.push('blocked state not explained');
 // 4) the real Chromium recogniser (no fake): must not break the page; shows a message
 const c4=await b.newContext({permissions:['microphone']});const {p:p4,errs:e4}=await open(c4,false);out.realSR=await p4.evaluate(()=>!!(window.SpeechRecognition||window.webkitSpeechRecognition));
 await p4.click('#vsBtn');await p4.waitForTimeout(4000);out.real=await state(p4);
 const errs=[...e1,...e2,...e3,...e4];if(errs.length)fail.push('page errors');
 console.log(JSON.stringify(out,null,0).slice(0,1600));console.log('errors',JSON.stringify(fail.length?fail:[]),'pageerrors',errs);
 await b.close();process.exit(fail.length?1:0)})();
