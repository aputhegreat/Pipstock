// Content-Security-Policy (prototype/csp.txt, sent by the site workflow): every page works under it
// with no refused load, including the TradingView widgets (sandboxed srcdoc frames inherit the
// policy), the Binance live price, fonts and the chart library. On GitHub's runners the real
// third-party hosts answer, so a host missing from the policy fails here before it reaches users.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
const CSP=fs.readFileSync(path.join(__dirname,'..','csp.txt'),'utf8').trim();
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1280,height:900}});const refused=[];
 p.on('console',m=>{const t=m.text();if(/Content Security Policy|Refused to (load|connect|frame|execute|apply)/i.test(t))refused.push(t.slice(0,220))});
 p.on('pageerror',e=>errs.push(e.message));const third={};p.on('response',r=>{try{const h=new URL(r.url()).host;if(h!=='proto.local')third[h]=(third[h]||0)+1}catch(e){}});
 p.on('websocket',w=>{try{third['ws:'+new URL(w.url()).host]=(third['ws:'+new URL(w.url()).host]||0)+1}catch(e){}});
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.continue().catch(()=>{});   // third parties: real network where there is one
  const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});
  r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':f.endsWith('.js')?'text/javascript':'text/html; charset=utf-8',headers:{'content-security-policy':CSP}})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_chartMode','"live"')});await p.reload();await p.waitForTimeout(800);
 for(const r of ['home','markets','inst-xauusd','inst-btcusd','crypto','us','us-aapl','dse','company-gp','chart-nvda','archive','backtest','savings','plans','profile','alerts','learn','methodology']){
  await p.evaluate(r=>{location.hash=r},r);await p.waitForTimeout(r.startsWith('inst-')||r.startsWith('us-')?2500:400)}
 // the live price box and chart frames were made (their content needs the network)
 await p.evaluate(()=>{location.hash='inst-xauusd'});await p.waitForTimeout(1500);
 check(await p.evaluate(()=>document.querySelectorAll('iframe.tv-frame, iframe.tv-frame-quote, iframe[srcdoc]').length>0),'TradingView frames present');
 check(refused.length===0,'refused by the policy: '+JSON.stringify([...new Set(refused)].slice(0,6)));
 console.log('third-party hosts that answered under the policy:',JSON.stringify(third));   // on GitHub's runners this lists TradingView, Binance, fonts
 // on GitHub's runners the network is open: the live pieces must really have loaded under the policy, or the policy is wrong
 if(process.env.CI==='true'){for(const h of ['s3.tradingview.com','fonts.googleapis.com','cdn.jsdelivr.net'])check(third[h]>0,'did not load under the policy: '+h+' '+JSON.stringify(third));
  check(third['ws:data-stream.binance.vision']>0||third['data-api.binance.vision']>0,'Binance did not load under the policy: '+JSON.stringify(third));
  // the chart library came from the CDN and passed its integrity (SRI) check: a wrong hash would leave it missing
  const v=await p.evaluate(()=>window.LightweightCharts&&LightweightCharts.version&&LightweightCharts.version());check(v==='5.2.1','chart library from the CDN: '+v);
  // the TradingView chart itself (its own frame inside our sandboxed one) loads under the policy, and live gold gets real PAXG prices
  await p.evaluate(()=>{location.hash='home'});await p.waitForTimeout(300);await p.evaluate(()=>{location.hash='inst-xauusd'});await p.waitForTimeout(9000);
  check(p.frames().some(fr=>/^https:\/\/([a-z0-9-]+\.)?(tradingview|tradingview-widget)\.com\//.test(fr.url())),'TradingView chart frame did not load: '+JSON.stringify(p.frames().map(fr=>fr.url().slice(0,60))));
  const tk=await p.evaluate(()=>{const e=document.querySelector('#tickPx');return e?e.textContent:''});check(/\d,\d{3}\.\d\d/.test(tk),'live gold got no real price: '+tk)}
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.filter(e=>!/tradingview|cookie/i.test(e)).concat(fail)));await b.close();process.exit(fail.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
