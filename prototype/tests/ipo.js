// IPO corner: status card, notices list (empty or filled), recent listings with summary numbers
// that match the table, the IPO alert toggle (browser check + Telegram line), phone width, Bangla.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
async function page(b,w=1280){const p=await b.newPage({viewport:{width:w,height:900}});p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))errs.push(m.text())});
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(200);return p}
const go=async(p,h)=>{await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(300)};
(async()=>{const b=await chromium.launch();const p=await page(b);const out={};
 await go(p,'ipo');const txt=await p.innerText('#view');check(/Right now/.test(txt)&&/IPO notices from DSE/.test(txt)&&/How an IPO works/.test(txt),'sections');
 const rec=await p.evaluate(()=>{const r=ipoRecent();return {n:r.length,rows:document.querySelectorAll('#view tr.link').length,below:r.filter(o=>o.fv&&o.price<o.fv).length}});out.recent=rec;
 if(rec.n){check(rec.rows===rec.n,'recent table rows');const kv=await p.innerText('.kv');check(kv.includes(String(rec.n)),'summary count')}
 // a fake IPO notice shows up and fires the browser alert once
 await p.evaluate(()=>{NEWS_DATA.unshift({t:'Subscription for the IPO of TESTCO PLC will start on 10 November',src:'DSE disclosures',time:'Sun 01 Nov',link:'https://www.dse.com.bd/x',co:[],tabs:['dse'],card:{en:{news:'',impact:'',watch:''},bn:{news:'',impact:'',watch:''}}});render(true)});
 check((await p.innerText('#view')).includes('TESTCO'),'IPO notice listed');
 await p.click('[data-ipoalert]');await p.waitForTimeout(150);out.on=await p.evaluate(()=>S.ipoAlert);check(out.on,'alert toggle');
 check(await p.evaluate(()=>checkAlerts())===0,'existing notice fired after turning on');
 await p.evaluate(()=>{NEWS_DATA.unshift({t:'IPO lottery result of TESTCO PLC',src:'DSE',time:'',link:'https://www.dse.com.bd/y',co:[],tabs:['dse'],card:{en:{news:'',impact:'',watch:''},bn:{news:'',impact:'',watch:''}}})});
 check(await p.evaluate(()=>checkAlerts())===1,'new IPO notice did not fire');check(await p.evaluate(()=>checkAlerts())===0,'IPO notice fired twice');
 out.line=await p.evaluate(()=>alLine());check(/IPO:news/.test(out.line),'Telegram line');
 check(await p.evaluate(()=>alRules().some(r=>r.sym==='IPO'&&r.news)),'JSON rules');
 const ph=await page(b,360);for(const l of ['en','bn']){await ph.evaluate(l=>{S.lang=l;save()},l);await go(ph,'ipo');await ph.evaluate(()=>render(true));await ph.waitForTimeout(200);
  if(await ph.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))fail.push('wider than a phone: '+l)}
 console.log(JSON.stringify(out));console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
