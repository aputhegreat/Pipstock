// Fault test for the page: builds a copy of the live page whose data is randomly broken
// (nulls, wrong types, missing fields), opens every screen and many company pages, and
// requires: no uncaught errors, no blank pages. Views that fall back are listed.
// Run after build_live.py:  node tests/fuzz.js   (LIVE_HTML may point to another build)
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const src=process.env.LIVE_HTML||path.join(__dirname,'..','live','index.html');
const lwd=path.dirname(require.resolve('lightweight-charts/package.json').replace(/package\.json$/,'dist/lightweight-charts.standalone.production.js'));const lw=[path.join(lwd,'lightweight-charts.standalone.production.js'),path.join(lwd,'dist','lightweight-charts.standalone.production.js')].find(f=>fs.existsSync(f));
let seed=Number(process.env.SEED||7);const rnd=()=>{seed=(seed*9301+49297)%233280;return seed/233280};
const JUNK=[null,'',0,-1,'abc',[],{},[null],{x:null},true];const junk=()=>JSON.parse(JSON.stringify(JUNK[Math.floor(rnd()*JUNK.length)]));
function mangle(v,depth=0,p=0.15){if(depth>7)return v;if(rnd()<p)return junk();
 if(Array.isArray(v))return v.map(x=>mangle(x,depth+1,p));
 if(v&&typeof v==='object'){const o={};for(const [k,x] of Object.entries(v)){if(rnd()<p/3)continue;o[k]=mangle(x,depth+1,p)}return o}return v}
const html0=fs.readFileSync(src,'utf8');const dataFile=path.join(path.dirname(src),'data.json'),candFile=path.join(path.dirname(src),'candles.json');
if(!fs.existsSync(dataFile)){console.log('no data.json: build_live.py first');process.exit(1)}
const live=JSON.parse(fs.readFileSync(dataFile,'utf8'));const cand=fs.existsSync(candFile)?JSON.parse(fs.readFileSync(candFile,'utf8')):{};const detailDir=path.join(path.dirname(src),'dse');
const codes=Object.keys(live.dse||{}).filter(c=>fs.existsSync(path.join(detailDir,c+'.json'))).slice(0,25);
const routes=['home','brief','news','markets','crypto','inst-xauusd','inst-btcusd','dse','screener','us','us-aapl','signals','archive','calendar','portfolio','calculators','calculator','learn','lesson-ratios','profile'];
(async()=>{const b=await chromium.launch();let failed=false;
 for(const round of [0,1,2]){
  const L2=round===0?live:mangle(live),C2=round===0?cand:mangle(cand),page=html0;
  const p=await b.newPage({viewport:{width:round===1?390:1280,height:900}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
  await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host==='proto.local'){if(u.pathname.startsWith('/dse/')){const f=path.join(detailDir,path.basename(decodeURIComponent(u.pathname)));
     if(!fs.existsSync(f))return r.fulfill({status:404,body:''});let d=JSON.parse(fs.readFileSync(f,'utf8'));if(round>0)d=mangle(d);return r.fulfill({body:JSON.stringify(d),contentType:'application/json'})}
    if(u.pathname==='/data.json')return r.fulfill({body:JSON.stringify(L2),contentType:'application/json'});
    if(u.pathname==='/candles.json')return r.fulfill({body:JSON.stringify(C2),contentType:'application/json'});
    return r.fulfill({body:page,contentType:'text/html; charset=utf-8'})}
   if(u.href.includes('lightweight-charts'))return r.fulfill({body:fs.readFileSync(lw),contentType:'application/javascript'});return r.abort()});
  await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_plan','"premium"')});await p.reload();await p.waitForTimeout(300);
  const blank=[];
  for(const r of [...routes,...codes.map(c=>'company-'+c.toLowerCase())]){await p.evaluate(r=>location.hash=r,r);await p.waitForTimeout(r.startsWith('company-')?350:120);
   if((await p.evaluate(()=>document.querySelector('#view').innerText.trim().length))<20)blank.push(r)}
  const fallbacks=await p.evaluate(()=>VIEW_ERRORS.slice());
  console.log(round===0?'real data':'broken data '+round,JSON.stringify({blank,fallbacks:fallbacks.slice(0,12),nFallbacks:fallbacks.length}),'errors',errs.slice(0,5));
  if(errs.length||blank.length||(round===0&&fallbacks.length))failed=true;
  await p.close()}
 await b.close();process.exit(failed?1:0)})();
