// Every page, in English and Bangla, on a laptop and a phone: no script errors, no broken values on
// screen (NaN, undefined, Infinity, null, [object Object]) and nothing wider than the screen.
const {chromium}=require('playwright');const fs=require('fs'),path=require('path');const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');
const lw=path.join(__dirname,'..','node_modules','lightweight-charts','dist','lightweight-charts.standalone.production.js');
(async()=>{const b=await chromium.launch();const out=[];
for(const [w,lang] of [[1280,'en'],[1280,'bn'],[390,'bn'],[390,'en']]){
 const p=await b.newPage({viewport:{width:w,height:900}});await p.addInitScript(()=>{window.WebSocket=function(){const o={close(){},send(){}};setTimeout(()=>o.onerror&&o.onerror(new Event('error')),0);return o}});  // no outside connections in tests
const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource|net::ERR/.test(m.text()))errs.push('console: '+m.text().slice(0,160))});
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.href.includes('lightweight-charts')&&fs.existsSync(lw))return r.fulfill({body:fs.readFileSync(lw),contentType:'application/javascript'});if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const fl=path.join(root,f);if(!fs.existsSync(fl))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(fl),contentType:f.endsWith('.json')?'application/json':'text/html'})});
 await p.goto('http://proto.local/');await p.evaluate(l=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_lang',JSON.stringify(l));localStorage.setItem('ps_plan','"premium"')},lang);await p.reload();await p.waitForTimeout(500);
 const routes=await p.evaluate(()=>[...Object.keys(V),'company-gp','company-squrpharma','company-1janatamf','us-aapl','inst-xauusd','inst-btcusd','inst-eurusd','compare-GP,BATBC']);
 for(const r of routes){await p.evaluate(r=>location.hash=r,r);await p.waitForTimeout(r.startsWith('company')?700:220);
  const res=await p.evaluate(()=>{const t=document.querySelector('main').innerText;const bad=(t.match(/[^\n]{0,40}(NaN|undefined|Infinity|\bnull\b|\[object Object\])[^\n]{0,30}/g)||[]).slice(0,3);return {bad,ve:(window.VIEW_ERRORS||[]).splice(0),over:document.documentElement.scrollWidth>innerWidth+1}});
  if(res.bad.length||res.ve.length||res.over||errs.length)out.push(`${w}/${lang} #${r}: ${res.bad.join(' | ')} ${res.ve.length?'VIEW_ERRORS='+res.ve:''} ${res.over?'OVERFLOW':''} ${errs.splice(0).join(' ; ')}`)}
 await p.close()}
console.log('fail',JSON.stringify(out));console.log('errors',JSON.stringify(out));await b.close();process.exit(out.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
