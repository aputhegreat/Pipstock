// Real data in place of the samples: DSE record dates and AGMs in the calendar and the portfolio hint,
// the US pages on engine data, the dividend calculator on the DSE page dividend, the privacy text.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.removeItem('ps_portfolio')});await p.reload();await p.waitForTimeout(200);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 // a DSE record date for a holding, as build_live writes it from DSE news; applyLive runs again with it
 const r=await p.evaluate(()=>{const code=Object.keys(CO).filter(c=>CO[c].price>0)[0];const d=new Date(Date.UTC(+TODAY.slice(0,4),+TODAY.slice(5,7)-1,+TODAY.slice(8,10)+9)).toISOString().slice(0,10);
  LIVE.cal=(LIVE.cal||[]).concat([{d,t:'—',m:'dse',k:'record',sym:code,ev:code+' record date (20% cash): hold the shares at the end of this day',imp:2,real:1},{d,t:'—',m:'dse',k:'agm',sym:'<img src=x onerror=alert(1)>',ev:'x',imp:1,real:1}]);
  LIVE.us=LIVE.us||{};applyLive();S.portfolio=[{code,qty:10,cost:1}];save();
  return {code,d,samples:CAL.filter(e=>!e.real&&e.k!=='mkt').map(e=>e.ev),bad:CAL.some(e=>e.sym&&/</.test(e.sym)),usSample:CAL.some(e=>e.m==='us'&&e.k!=='mkt')}});
 out.r=r;check(r.samples.length===0,'no sample dates left: '+r.samples.slice(0,3));check(!r.bad,'symbol cleaned');check(!r.usSample,'no sample US dates');
 await p.evaluate(()=>{location.hash='calendar'});await p.waitForTimeout(300);const cal=await p.innerText('main');
 check(/From DSE company news/.test(cal)&&!/Mostly placeholder/.test(cal),'calendar says where the dates come from');
 await p.evaluate(()=>{location.hash='portfolio'});await p.waitForTimeout(500);const pf=await p.innerText('main');
 check(pf.includes(r.code+' record date is')&&pf.includes('(DSE)')&&!/\(sample\)/.test(pf),'portfolio hint uses the DSE date');
 // US pages
 const us=await p.evaluate(()=>usLive());
 await p.evaluate(()=>{location.hash='us'});await p.waitForTimeout(300);const ut=await p.innerText('main');
 if(us){check(!/Placeholder/i.test(ut)&&/EPS GROWTH|EPS growth/i.test(ut),'US list on engine data');
  await p.evaluate(()=>{location.hash='us-aapl'});await p.waitForTimeout(300);const at=await p.innerText('main');check(!/placeholder|full build/i.test(at)&&/SEC/.test(at),'US company page on engine data')}
 else check(/Placeholder/i.test(ut),'without engine data the US page says it is a sample');
 // dividend calculator: the DSE page's last dividend when the data has it
 const dv=await p.evaluate(()=>Object.values(DIV).some(x=>x.live));
 await p.evaluate(()=>{location.hash='calculators'});await p.waitForTimeout(300);
 const src=await p.evaluate(()=>{const t=document.querySelector('[data-tab="dse"],[data-pane="dse"]');if(t)t.click();return (document.getElementById('ds-src')||{}).textContent||''});
 if(dv)check(!/sample figure|placeholder/i.test(src)||src==='', 'calculator uses DSE dividends: '+src);
 // a DSE price outside the daily limit is marked unverified and gets no price alert
 const uv=await p.evaluate(()=>{const c=Object.keys(CO).find(k=>CO[k].detail&&CO[k].price>0);CO[c].pc=true;S.watch=[c];S.alerts={[c]:{above:0.01,below:null,move:null,news:false}};const before=S.alertLog.length;checkAlerts();return {c,fired:S.alertLog.length-before}});
 check(uv.fired===0,'alert fired on an unverified price');await p.evaluate(c=>{location.hash='company-'+c.toLowerCase()},uv.c);await p.waitForTimeout(900);check(/Unverified price/.test(await p.innerText('main')),'unverified price shown on the company page');
 // live chart: TradingView in a sandboxed frame that cannot reach this page's data; the Pipstock chart is one tap away
 await p.evaluate(()=>{localStorage.removeItem('ps_chartMode');location.hash='inst-xauusd'});await p.waitForTimeout(400);
 const tv=await p.evaluate(()=>{const f=document.querySelector('iframe.tv-frame');return f?{sb:f.getAttribute('sandbox'),doc:f.getAttribute('srcdoc')}:null});
 check(tv&&!/allow-same-origin/.test(tv.sb)&&/OANDA:XAUUSD/.test(tv.doc)&&/s3\.tradingview\.com\/external-embedding\/embed-widget-advanced-chart\.js/.test(tv.doc),'live chart frame: '+JSON.stringify(tv&&tv.sb));
 check(/not live/.test(await p.innerText('main')),'Pipstock price marked as not live');
 await p.click('[data-chartmode="analysis"]');await p.waitForTimeout(300);check(!(await p.$('iframe.tv-frame'))&&!!(await p.$('.sc-host')),'switch to Pipstock analysis');
 await p.evaluate(()=>{location.hash='us-aapl'});await p.waitForTimeout(300);check(!!(await p.$('.sc-host')),'choice remembered');await p.click('[data-chartmode="live"]');await p.waitForTimeout(300);check(/NASDAQ:AAPL/.test(await p.evaluate(()=>(document.querySelector('iframe.tv-frame')||{}).getAttribute&&document.querySelector('iframe.tv-frame').getAttribute('srcdoc')||'')),'US stock live chart');
 // live price box: TradingView single quote for gold, forex and US stocks; crypto uses the Binance stream instead
 await p.evaluate(()=>{location.hash='inst-xauusd'});await p.waitForTimeout(300);
 const q=await p.evaluate(()=>{const f=document.querySelector('iframe.tv-frame-quote');return f?{sb:f.getAttribute('sandbox'),doc:f.getAttribute('srcdoc')}:null});
 check(q&&!/allow-same-origin/.test(q.sb)&&/embed-widget-single-quote\.js/.test(q.doc)&&/OANDA:XAUUSD/.test(q.doc),'live price box on gold');
 await p.evaluate(()=>{location.hash='us-aapl'});await p.waitForTimeout(300);check(!!(await p.$('iframe.tv-frame-quote')),'live price box on US stocks');
 await p.evaluate(()=>{location.hash='inst-btcusd'});await p.waitForTimeout(300);check(!(await p.$('iframe.tv-frame-quote'))&&!!(await p.$('#livePx')),'crypto uses the Binance stream');
 const ws=await p.evaluate(()=>{const seen=[];const W=window.WebSocket;window.WebSocket=function(u){seen.push(u);return {close(){}}};liveCrypto('btcusd');window.WebSocket=W;return seen});
 check(ws[0]==='wss://data-stream.binance.vision/ws/btcusdt@ticker','Binance per-second stream: '+ws);
 await p.evaluate(()=>{bnShow('btcusd',77550.5,1.2)});check(/77,55/.test(await p.innerText('#livePx'))&&/every second/.test(await p.innerText('#livePx')),'stream price shown');
 // live price source follows the broker in Profile and can be changed
 const fd=await p.evaluate(()=>{S.broker.cfd='exness-std';S.broker.crypto='binance-spot';save();['feed_fx','feed_crypto'].forEach(k=>localStorage.removeItem('ps_'+k));return {g:tvSym('xauusd'),b:tvSym('btcusd'),u:tvSym('aapl')}});
 check(fd.g==='OANDA:XAUUSD'&&fd.b==='BINANCE:BTCUSDT'&&fd.u==='NASDAQ:AAPL','sources: '+JSON.stringify(fd));
 await p.evaluate(()=>{location.hash='inst-xauusd'});await p.waitForTimeout(300);check(/Exness does not publish its live prices/.test(await p.innerText('main'))&&!(await p.$('#feedSel option[value=EXNESS]')),'Exness: explained, not offered');
 await p.selectOption('#feedSel','FOREXCOM');await p.waitForTimeout(300);check(/FOREXCOM:XAUUSD/.test(await p.evaluate(()=>document.querySelector('iframe.tv-frame-quote').getAttribute('srcdoc'))),'switch to FOREX.com');
 await p.evaluate(()=>{location.hash='inst-ethusd'});await p.waitForTimeout(300);await p.selectOption('#feedSel','COINBASE');await p.waitForTimeout(300);
 const cb=await p.evaluate(()=>({sym:tvSym('ethusd'),box:!!document.querySelector('iframe.tv-frame-quote'),bn:!!document.getElementById('livePx')}));check(cb.sym==='COINBASE:ETHUSD'&&cb.box&&!cb.bn,'Coinbase via TradingView: '+JSON.stringify(cb));
 await p.evaluate(()=>{store.set('feed_crypto','BINANCE');store.set('feed_fx',null)});
 await p.evaluate(()=>{location.hash='profile'});await p.waitForTimeout(300);check(!/in this prototype/.test(await p.innerText('main')),'privacy text is current');
 // results by month on the archive page: built from the track record; broken rows are dropped, open signals never count
 await p.evaluate(()=>{LIVE.archive_months=[['2026-10',7,5,0,-5],['2026-11',13,5,3,2.48],['<img>',1,1,1,1],['2026-12',1,5,9,1],['2027-01',NaN,0,0,0]];location.hash='home';location.hash='archive'});await p.waitForTimeout(300);
 const am=await p.evaluate(()=>{const c=[...document.querySelectorAll('.card')].find(x=>/Results by month/.test(x.textContent));return c&&{bars:c.querySelectorAll('.ar-m').length,t:c.textContent,img:!!c.querySelector('img')}});
 check(am&&am.bars===2&&/Oct 2026/.test(am.t)&&/\+2\.5R/.test(am.t)&&/−5\.0R/.test(am.t)&&/60%/.test(am.t)&&/Fewer than 30 closed/.test(am.t)&&!am.img,'results by month: '+JSON.stringify(am&&{bars:am.bars,img:am.img}));
 await p.evaluate(()=>{LIVE.archive_months=[];location.hash='home';location.hash='archive'});await p.waitForTimeout(200);check(!/Results by month/.test(await p.innerText('main')),'no month card without data');
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
