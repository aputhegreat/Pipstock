// Bangla mode: the Hind Siliguri font loads and is used, most interface text is Bangla,
// and switching back to English leaves no Bangla in the interface.
// Font files: FONT_DIR=<folder with hind-siliguri-bengali-*-normal.woff2> (from @fontsource/hind-siliguri).
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const html=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8');
const FD=process.env.FONT_DIR;const lwd=path.dirname(require.resolve('lightweight-charts/package.json').replace(/package\.json$/,'dist/lightweight-charts.standalone.production.js'));const lw=[path.join(lwd,'lightweight-charts.standalone.production.js'),path.join(lwd,'dist','lightweight-charts.standalone.production.js')].find(f=>fs.existsSync(f));
(async()=>{const b=await chromium.launch();
 for(const w of [1440,390]){const p=await b.newPage({viewport:{width:w,height:900}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
  await p.route('**/*',r=>{const u=r.request().url();
   if(u.startsWith('http://proto.local'))return r.fulfill({body:html,contentType:'text/html; charset=utf-8'});
   if(u.includes('lightweight-charts'))return r.fulfill({body:fs.readFileSync(lw),contentType:'application/javascript'});
   if(u.includes('fonts.googleapis.com')&&FD)return r.fulfill({contentType:'text/css',body:[400,600,700].map(x=>`@font-face{font-family:'Hind Siliguri';font-weight:${x};src:url(http://font.local/${x}.woff2) format('woff2');unicode-range:U+0951-0952,U+0964-0965,U+0980-09FE,U+1CD0-1CF9,U+200C-200D,U+20B9,U+25CC,U+A8F1;}`).join('')});
   if(u.startsWith('http://font.local/')&&FD){const x=u.split('/').pop().split('.')[0];return r.fulfill({body:fs.readFileSync(path.join(FD,`hind-siliguri-bengali-${x}-normal.woff2`)),contentType:'font/woff2'})}
   return r.abort()});
  await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_lang','"bn"')});await p.reload();await p.waitForTimeout(600);
  const out={};
  for(const r of ['home','news','calendar','calculators','portfolio','profile']){await p.evaluate(r=>location.hash=r,r);await p.waitForTimeout(250);
   out[r]=await p.evaluate(()=>{let bn=0,en=0;const wk=document.createTreeWalker(document.querySelector('#view'),NodeFilter.SHOW_TEXT);let n;while(n=wk.nextNode()){const s=n.nodeValue.trim();if(!s||n.parentElement.closest('script,style,svg'))continue;if(/[ঀ-৿]/.test(s))bn++;else if(/[a-z]{4}/.test(s))en++}return Math.round(100*bn/(bn+en))+'% Bangla'});
   await p.screenshot({path:`bn-${r}-${w}.png`})}
  await p.evaluate(()=>document.fonts.ready);
  out.font=await p.evaluate(()=>[document.fonts.check('600 16px "Hind Siliguri"','বাংলা'),[...document.fonts].filter(f=>f.family.includes('Hind')&&f.status==='loaded').length]);
  await p.evaluate(()=>{const b=document.querySelector('#lang-en');b&&b.click()});await p.waitForTimeout(300);
  out.backToEn=await p.evaluate(()=>{const t=document.querySelector('#view').innerText+document.querySelector('#rail').innerText;return (t.match(/[ঀ-৿]+/g)||[]).slice(0,5)});
  console.log(w,JSON.stringify(out),'errors',errs);await p.close()}
 await b.close()})();
