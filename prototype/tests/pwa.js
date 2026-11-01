// Install as an app: served from a real local web server, the page registers its service
// worker, Chrome finds a valid manifest with no installability errors, and after going offline
// the page and a company file still load from the cache with an offline notice.
const {chromium}=require('playwright');const path=require('path');const {spawn}=require('child_process');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const port=8700+Math.floor(Math.random()*200);
const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
(async()=>{const srv=spawn('python3',['-m','http.server',String(port),'--bind','127.0.0.1','--directory',root],{stdio:'ignore'});
 for(let i=0;i<40;i++){try{await new Promise((ok,no)=>require('http').get(`http://127.0.0.1:${port}/`,r=>{r.resume();ok()}).on('error',no));break}catch(e){await new Promise(r=>setTimeout(r,250))}}const base=`http://127.0.0.1:${port}/`;const out={};
 const b=await chromium.launch();const ctx=await b.newContext();const p=await ctx.newPage();
 p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(/offline support unavailable/.test(m.text()))errs.push(m.text());if(m.type()==='error'&&!/Failed to load resource|ERR_INTERNET_DISCONNECTED|fonts|cdn|unpkg/i.test(m.text()))errs.push(m.text())});
 await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/,r=>r.abort());
 await p.goto(base);await p.evaluate(()=>localStorage.setItem('ps_consent','false'));await p.reload();
 out.sw=await p.evaluate(async()=>{const r=await Promise.race([navigator.serviceWorker.ready.then(()=>'ready'),new Promise(r=>setTimeout(()=>r('timeout'),25000))]);if(r==='ready')return r;const regs=await navigator.serviceWorker.getRegistrations();return 'timeout; registrations='+regs.length+'; secure='+isSecureContext+'; state='+document.readyState+'; canSW='+(typeof canSW==='function'&&canSW())});
 check(out.sw==='ready','service worker not ready: '+out.sw);
 const cdp=await ctx.newCDPSession(p);
 const man=await cdp.send('Page.getAppManifest');out.manifestErrors=man.errors;check(man.url&&man.url.endsWith('manifest.webmanifest')&&!man.errors.length,'manifest errors: '+JSON.stringify(man.errors));
 const inst=await cdp.send('Page.getInstallabilityErrors').catch(e=>({installabilityErrors:[{errorId:'cdp:'+e.message}]}));out.installErrors=inst.installabilityErrors.map(e=>e.errorId);
 check(!out.installErrors.length,'not installable: '+out.installErrors.join(','));
 // a company file is cached once opened
 const code=await p.evaluate(()=>Object.keys(CO).find(c=>CO[c].detail));
 if(code){await p.evaluate(c=>{location.hash='company-'+c.toLowerCase()},code);await p.waitForSelector('#cf-overview',{timeout:8000}).catch(()=>{})}
 await p.reload();await p.waitForTimeout(800);   // second load: the page is now controlled and cached
 // offline
 await ctx.setOffline(true);
 await p.goto(base+'#home').catch(e=>errs.push('offline load: '+e.message));await p.waitForTimeout(600);
 out.offline=await p.evaluate(()=>({title:document.title,home:!!document.querySelector('.pagehead h1'),bar:(document.getElementById('offlineBar')||{}).textContent||null}));
 check(out.offline.home,'page did not open offline');check(/offline/i.test(out.offline.bar||''),'no offline notice');
 if(code){await p.evaluate(c=>{location.hash='company-'+c.toLowerCase()},code);await p.waitForSelector('#cf-overview',{timeout:6000}).catch(()=>{});out.offlineCompany=!!(await p.$('#cf-overview'));check(out.offlineCompany,'company page not available offline')}
 await ctx.setOffline(false);await p.evaluate(()=>window.dispatchEvent(new Event('online')));await p.waitForTimeout(100);check(!(await p.$('#offlineBar')),'offline notice stays online');
 // install card on the profile page
 await p.evaluate(()=>{location.hash='profile'});await p.waitForTimeout(200);check(/Install the app/.test(await p.innerText('#installCard')),'install card');
 // inside a frame the page must not register a worker and must explain
 const f=await ctx.newPage();await f.setContent(`<iframe src="${base}#profile" style="width:1000px;height:800px"></iframe>`);await f.waitForTimeout(1500);
 const fr=f.frames()[1];out.frame=fr?await fr.evaluate(()=>({sw:!!(navigator.serviceWorker&&navigator.serviceWorker.controller),txt:(document.querySelector('#installCard')||{}).innerText||''})):null;
 check(out.frame&&/inside another page/.test(out.frame.txt),'frame explanation');
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));
 await b.close();srv.kill();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
