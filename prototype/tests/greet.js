// Greeting: no placeholder name; uses the profile name (or the sync username) and the time of day
// in Dhaka now, not the time of the data.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
(async()=>{const b=await chromium.launch();const p=await b.newPage();p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_profile',JSON.stringify({name:'Rahim A.',risk:'balanced'}))});await p.reload();await p.waitForTimeout(300);
 const t=await p.evaluate(()=>({h1:document.querySelector('.pagehead h1').textContent,chip:document.querySelector('#profileChip').textContent,name:S.profile.name,want:dhakaHour()}));
 check(!/Rahim/.test(t.h1+t.chip),'placeholder name still shown');check(t.name==='','old placeholder not cleared');
 const exp=t.want>=5&&t.want<12?'Good morning':t.want<17&&t.want>=12?'Good afternoon':'Good evening';check(t.h1.startsWith(exp),'greeting does not follow the clock: '+t.h1+' / hour '+t.want);
 await p.evaluate(()=>{S.profile.name='Karim Uddin';save();render(true)});await p.waitForTimeout(150);
 const t2=await p.evaluate(()=>({h1:document.querySelector('.pagehead h1').textContent,chip:document.querySelector('#profileChip').textContent}));
 check(/, Karim$/.test(t2.h1)&&/^Karim · Profile/.test(t2.chip),'profile name not used: '+JSON.stringify(t2));
 await p.evaluate(()=>{S.profile.name='<img src=x onerror=alert(1)>';save();render(true)});check(!(await p.$('.pagehead h1 img')),'name not escaped');
 console.log(JSON.stringify({t,t2}));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
