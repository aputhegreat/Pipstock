// Learn: every lesson renders with its diagrams (no overflow), quiz answers mark right and wrong, progress is saved.

const {chromium}=require('playwright');const fs=require('fs');const html=fs.readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
(async()=>{const b=await chromium.launch();
for(const [w,lang,theme] of [[1440,'en','light'],[390,'bn','dark']]){const p=await b.newPage({viewport:{width:w,height:900}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.route('**/*',r=>r.request().url().startsWith('http://proto.local')?r.fulfill({body:html,contentType:'text/html; charset=utf-8'}):r.abort());
await p.goto('http://proto.local/');await p.evaluate(([l,t])=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_lang',JSON.stringify(l));localStorage.setItem('ps_theme',JSON.stringify(t))},[lang,theme]);await p.reload();await p.waitForTimeout(200);
await p.evaluate(()=>location.hash='learn');await p.waitForTimeout(200);const out={tiles:await p.$$eval('.lz-tile',x=>x.length)};
await p.screenshot({path:`learn-${w}.png`,fullPage:false});
await p.click('[data-lztrack="dse"]');out.dse=await p.$$eval('.lz-tile',x=>x.length);
const ids=await p.evaluate(()=>LESSONS.map(l=>l.id));const over=[];let svgs=0;
for(const id of ids){await p.evaluate(i=>location.hash='lesson-'+i,id);await p.waitForTimeout(120);svgs+=await p.$$eval('.lz-fig svg',x=>x.length);if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))over.push(id);}
out.svgs=svgs;out.over=over;
await p.evaluate(()=>location.hash='lesson-position-size');await p.waitForTimeout(200);await p.screenshot({path:`lesson-${w}.png`,fullPage:true});
await p.click('.lz-q[data-q="0"] .lz-opt >> nth=0');out.why=await p.textContent('.lz-q[data-q="0"] .lz-why');out.marks=await p.$$eval('.lz-q[data-q="0"] .lz-opt',x=>x.map(y=>y.className));
await p.click('[data-lzdone]');await p.reload();await p.waitForTimeout(200);await p.evaluate(()=>location.hash='learn');await p.waitForTimeout(150);out.done=await p.textContent('.lz-prog b');
console.log(w,JSON.stringify(out),'errors',errs);await p.close()}
await b.close()})();
