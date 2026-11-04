// Strategy tester: the arithmetic on prices worked out by hand, the page on the built data (DSE and
// forex/crypto), wrong input, and a tampered saved setting.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_bt',JSON.stringify({src:'dse',code:'<img src=x onerror=window.PWN=1>',st:'nope',a:-5,b:900,cost:'abc'}))});await p.reload();await p.waitForTimeout(300);return p}
(async()=>{const b=await chromium.launch();const p=await page(b);
 // 1. arithmetic. Breakout N=20: flat at 100, a close at 110 on day 25 buys at day 26's open (110),
 // a close at 90 on day 30 sells at day 31's open (95). Cost 1% each way: 100*0.99/110*95*0.99 = 84.64...
 const m=await p.evaluate(()=>{const bars=[];for(let i=0;i<40;i++){let o=100,c=100;if(i===25)c=110;if(i>=26&&i<=29){o=110;c=110}if(i===30){o=110;c=90}if(i>30){o=95;c=95}if(i===31)o=95;bars.push([i*86400,o,Math.max(o,c),Math.min(o,c),c,1])}
  const r=btSim(bars,{st:'brk',n:20,cost:1});
  // RSI on a steady rise then a steady fall: it must go above 70 and later below 30
  const up=[];for(let i=0;i<30;i++)up.push(100+i);for(let i=0;i<30;i++)up.push(129-i*2);const rs=btRsi(up);
  return{trades:r.trades.length,ret:r.ret,t:r.trades[0],open:r.open,bh:r.bhRet,dd:r.dd,rsHi:Math.max(...rs.filter(x=>x!=null)),rsLo:Math.min(...rs.slice(40).filter(x=>x!=null)),sma:btSma([1,2,3,4,5],3)}});
 const exp=100*0.99/110*95*0.99-100;
 check(m.trades===1&&Math.abs(m.ret-exp)<1e-9&&m.t.p0===110&&m.t.p1===95&&m.t.t0===26*86400&&m.t.t1===31*86400&&!m.open,'breakout arithmetic: '+JSON.stringify(m));
 check(Math.abs(m.bh-(100*0.99/100*95-100))<1e-9,'buy and hold from the first tradable day: '+m.bh);
 check(m.rsHi>70&&m.rsLo<30&&JSON.stringify(m.sma)==='[null,null,2,3,4]','RSI and averages: '+JSON.stringify([m.rsHi,m.rsLo,m.sma]));
 // 2. tampered saved setting is cleaned; the page still works
 await p.evaluate(()=>{location.hash='backtest'});await p.waitForTimeout(600);
 const t1=await p.evaluate(()=>({pwn:!!window.PWN,code:$('#bt-code').value,st:$('#bt-st').value,a:$('#bt-a').value,b:$('#bt-b').value,out:$('#btOut').textContent}));
 check(!t1.pwn&&t1.st==='rsi'&&t1.a==='5'&&t1.b==='95','tampered settings cleaned: '+JSON.stringify(t1));
 check(/not a DSE code/.test(t1.out),'bad code explained: '+t1.out.slice(0,80));
 // 3. a real DSE company from the built data
 const code=await p.evaluate(()=>Object.keys(CO).find(c=>CO[c].price>0&&LIVE.dse_codes!==0)||'GP');
 await p.fill('#bt-code',code);await p.waitForTimeout(1500);
 let o=await p.evaluate(()=>({out:$('#btOut').textContent,ret:($('#btRet')||{}).textContent,bh:($('#btBh')||{}).textContent,svg:!!$('#btSvg')}));
 check(o.svg&&/[+−]?\d/.test(o.ret)&&/[+−]?\d/.test(o.bh)&&/DSE day-end prices/.test(o.out)&&!/NaN|undefined|Infinity/.test(o.out),'DSE result shown: '+JSON.stringify(o).slice(0,200));
 // rule switch re-renders the fields; the hover tooltip shows a date and both values
 await p.selectOption('#bt-st','ma');await p.waitForTimeout(800);
 o=await p.evaluate(()=>({fast:!!$('#bt-fast'),slow:!!$('#bt-slow'),help:$('#bt-st-h').textContent,out:$('#btOut').textContent}));
 check(o.fast&&o.slow&&/crosses above/.test(o.help)&&!/NaN|undefined/.test(o.out),'moving-average fields: '+JSON.stringify(o).slice(0,160));
 const box=await p.$('#btSvg');if(box){const bb=await box.boundingBox();await p.mouse.move(bb.x+bb.width/2,bb.y+bb.height/2);await p.waitForTimeout(100);
  const tip=await p.evaluate(()=>{const t=$('#btTip');return t&&!t.hidden?t.textContent:''});check(/Rule ৳[\d,.]+ · Hold ৳[\d,.]+/.test(tip),'tooltip: '+tip)}
 await p.fill('#bt-slow','3');await p.waitForTimeout(500);
 check(await p.evaluate(()=>BT.slow>BT.fast),'slow average is kept longer than the fast one');
 // 4. forex/crypto from candles.json
 await p.selectOption('#bt-src','inst');await p.waitForTimeout(400);await p.selectOption('#bt-inst','btcusd');await p.waitForTimeout(2000);
 o=await p.evaluate(()=>({out:$('#btOut').textContent,cost:$('#bt-cost').value}));
 check(/BTCUSD/.test(o.out)&&/Twelve Data, Binance/.test(o.out)&&o.cost==='0.1'&&!/NaN|undefined/.test(o.out),'crypto result: '+JSON.stringify(o).slice(0,200));
 // 5. Bangla, phone width: no overflow
 await p.setViewportSize({width:390,height:844});await p.evaluate(()=>{S.lang='bn';save();render()});await p.waitForTimeout(800);
 o=await p.evaluate(()=>({w:document.documentElement.scrollWidth,t:$('main').innerText}));
 check(o.w<=391&&/কৌশল যাচাই/.test(o.t)&&/লেনদেনের দিন/.test(o.t),'Bangla phone view: '+o.w);
 // listed among the tools
 await p.evaluate(()=>{location.hash='tools'});await p.waitForTimeout(300);check(await p.evaluate(()=>!!document.querySelector('a[href="#backtest"]')),'in the tools hub');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
