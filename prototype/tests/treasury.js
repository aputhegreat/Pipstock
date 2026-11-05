// Treasury bills and bonds on the Savings page, from the engine's Bangladesh Bank file: the numbers
// as published, the change against the previous auction once there is one, junk dropped, Bangla.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');const fail=[],errs=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1280,height:900}});p.on('pageerror',e=>errs.push(e.message));
 await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
  if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false')});await p.reload();await p.waitForTimeout(300);
 const T={auctions:[{d:'2026-11-02',kind:'bill',days:91,cutoff:8.3695,name:'91 days T.Bill',left:'91 days',accepted_cr:3000},{d:'2026-11-02',kind:'bill',days:364,cutoff:8.6,accepted_cr:1500},
   {d:'2026-11-04',kind:'bond',days:730,cutoff:8.55,accepted_cr:5000},{d:'2026-11-04',kind:'frt',days:1095,cutoff:9.1894,accepted_cr:800},
   {d:'2026-11-04',kind:'bond',days:730,cutoff:85.5},{d:'<img src=x onerror=alert(1)>',kind:'bill',days:91,cutoff:8},{d:'2026-11-04',kind:'stock',days:1,cutoff:8}],
  curve:[{tenor:2,yield:8.55},{tenor:5,yield:8.46},{tenor:99,yield:8}],curve_date:'2026-11-04',history:[]};
 const card=async()=>p.evaluate(()=>{const c=[...document.querySelectorAll('.card')].find(x=>/Treasury bills and bonds|ট্রেজারি বিল ও বন্ড/.test(x.querySelector('h2')?x.querySelector('h2').textContent:''));return c?{t:c.innerText,rows:c.querySelectorAll('tbody tr').length,img:!!c.querySelector('img'),heads:[...c.querySelectorAll('th')].map(h=>h.textContent),src:!!c.querySelector('a[href="https://www.bb.org.bd/en/index.php/monetaryactivity/treasury"]')}:null});
 const show=async t=>{await p.evaluate(t=>{LIVE.treasury=trClean(t);location.hash='home';location.hash='savings'},t);await p.waitForTimeout(300);return card()};
 let c=await show(T);
 check(c&&c.rows===4&&!c.img&&c.src,'four good rows, junk dropped, source linked: '+JSON.stringify(c&&{rows:c.rows,img:c.img,src:c.src}));
 check(c&&/91-day Treasury bill/.test(c.t)&&/8\.37%/.test(c.t)&&/Treasury bond, 2 years left/.test(c.t)&&/3-year floating-rate bond/.test(c.t)&&/9\.19%/.test(c.t),'names and yields');
 check(c&&/2 yr 8\.55%/.test(c.t)&&!/99 yr/.test(c.t)&&/4 Nov 2026/.test(c.t),'bond curve and its date');
 check(c&&!c.heads.includes('Change'),'no change column without an earlier auction');
 // with an earlier 91-day auction, the change shows
 c=await show({...T,history:[{d:'2026-10-26',kind:'bill',days:91,cutoff:8.5},{d:'2026-11-02',kind:'bill',days:91,cutoff:8.3695}]});
 check(c&&c.heads.includes('Change')&&/−0\.13/.test(c.t),'change against the previous auction: '+(c&&c.t.slice(0,300)));
 // too few good rows: no card rather than half a table
 c=await show({auctions:[T.auctions[0]],curve:[],history:[]});check(c===null,'no card with too little data');
 // the built data (from the saved Bangladesh Bank page) shows too
 await p.reload();await p.waitForTimeout(300);await p.evaluate(()=>{location.hash='savings'});await p.waitForTimeout(300);c=await card();
 check(c&&c.rows>=4&&/%/.test(c.t),'built data shown: '+(c&&c.rows));
 // Bangla, phone
 await p.setViewportSize({width:390,height:844});await p.evaluate(()=>{S.lang='bn';save();render()});await p.waitForTimeout(300);c=await card();
 check(c&&/৯১ দিনের ট্রেজারি বিল/.test(c.t)&&await p.evaluate(()=>document.documentElement.scrollWidth<=391),'Bangla digits and no overflow: '+(c&&c.t.slice(0,80)));
 await p.evaluate(()=>{location.hash='methodology'});await p.waitForTimeout(300);check(/বাংলাদেশ ব্যাংক: নিলামের ফলের পেজ/.test(await p.innerText('main')),'listed on the sources page');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(errs.concat(fail)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
