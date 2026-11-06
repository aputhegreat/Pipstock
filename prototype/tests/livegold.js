// Live gold card: PAXG/USDT from Binance's stream on Pipstock's own chart (a fake stream here, a price every 200 ms);
// the price and arrow update, the chart gets points, the Exness button shows for Exness users, it stops on leaving.
const {chromium}=require('playwright');const fs=require('fs'),path=require('path');const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
const lw=require.resolve('lightweight-charts/package.json').replace(/package\.json$/,'dist/lightweight-charts.standalone.production.js');
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1280,height:900}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
await p.addInitScript(()=>{const real=window.WebSocket;window.WebSocket=function(url){const ws={url,readyState:1,close(){clearInterval(this.iv)}};window.__wsurl=url;let px=4040,t=Date.now();
 setTimeout(()=>{ws.onopen&&ws.onopen();ws.iv=setInterval(()=>{px+=(Math.sin(t/7e3)*0.8);t+=1000;ws.onmessage&&ws.onmessage({data:JSON.stringify({c:String(px.toFixed(2)),E:t,P:'0.1'})})},200)},50);return ws}});
await p.route('**/*',r=>{const u=r.request().url();if(u.includes('lightweight-charts'))return r.fulfill({body:fs.readFileSync(lw),contentType:'application/javascript'});const U=new URL(u);if(U.host!=='proto.local')return r.abort();const f=U.pathname==='/'?'/index.html':U.pathname;const fl=path.join(root,f);if(!fs.existsSync(fl))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(fl),contentType:f.endsWith('.json')?'application/json':'text/html'})});
await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_lang','"bn"');localStorage.setItem('ps_broker',JSON.stringify({cfd:'exness-std',crypto:'binance'}))});await p.reload();await p.waitForTimeout(400);
await p.evaluate(()=>{location.hash='inst-xauusd'});await p.waitForTimeout(6000);
check(await p.evaluate(()=>window.__wsurl)==='wss://data-stream.binance.vision/ws/paxgusdt@ticker','stream address');
check(/লাইভ\s+4,0\d\d\.\d\d\s+[▲▼•]/.test(await p.evaluate(()=>$('#tickPx').textContent)),'live price shown: '+await p.evaluate(()=>$('#tickPx').textContent));
check(await p.evaluate(()=>TK_N>0&&!!document.querySelector('#tickChart canvas')),'chart gets points');
check(await p.evaluate(()=>!!document.querySelector('a[href="https://my.exness.com/webtrading/"]')),'Exness button for Exness users');
check(/PAXG/.test(await p.innerText('.tick-card'))&&/০\.২%/.test(await p.innerText('.tick-card')),'says it is PAXG and how far from spot');
await p.evaluate(()=>{location.hash='home'});await p.waitForTimeout(300);check(await p.evaluate(()=>TK_WS===null&&TK_CH===null),'stops when leaving the page');
console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
