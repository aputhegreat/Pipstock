// Light first screen for slow phones: the page holds only the code (data in data.json) and stays under a size budget, chart candles are not
// downloaded until a chart opens, and charts then show real prices (never invented bars).
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');const zlib=require('zlib');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
const lw=(()=>{for(const p of [path.join(__dirname,'..','node_modules','lightweight-charts','dist','lightweight-charts.standalone.production.js')])if(fs.existsSync(p))return p;return null})();
(async()=>{const page=fs.readFileSync(path.join(root,'index.html')),gz=zlib.gzipSync(page,{level:9}).length;
 check(gz<300*1024,`page (code only) is ${Math.round(gz/1024)} KB compressed (budget 300 KB)`);check(/const LIVE_URL="data\.json"/.test(page.toString())&&!/const LIVE=\{/.test(page.toString()),'data is kept out of the page');
 const dj=path.join(root,'data.json');check(fs.existsSync(dj)&&zlib.gzipSync(fs.readFileSync(dj),{level:9}).length<160*1024,'data.json written and under 160 KB compressed');check(fs.existsSync(path.join(root,'candles.json')),'candles.json written');
 const b=await chromium.launch();const p=await b.newPage();p.on('pageerror',e=>errs.push(e.message));const got=[];
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(lw&&u.href.includes('lightweight-charts'))return r.fulfill({body:fs.readFileSync(lw),contentType:'application/javascript'});if(u.host!=='proto.local')return r.abort();got.push(u.pathname);
  const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_chartMode','"analysis"')});await p.reload();await p.waitForTimeout(500);
 check(!got.includes('/candles.json'),'candles downloaded on Home');
 const atr=await p.evaluate(()=>INSTR.xauusd.atr4);check(atr>0,'ATR still worked out without the full candles');
 if(lw)for(const r of ['inst-xauusd','inst-btcusd','us-aapl']){await p.evaluate(r=>location.hash=r,r);await p.waitForTimeout(1200);
  const t=await p.evaluate(()=>{const h=document.querySelector('.sc-host .sc-srcb');return h?h.textContent:''});check(/Real prices/.test(t),r+' chart: '+t)}
 check(got.filter(x=>x==='/candles.json').length===1,'candles.json loaded once: '+got.filter(x=>x==='/candles.json').length);
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
