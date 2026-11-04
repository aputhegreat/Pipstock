// Smart search and voice search: Bangla and English phrases (as a speech recogniser would write them)
// must put the right result first; a simulated recogniser drives the voice panel end to end.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const src=process.env.LIVE_HTML||path.join(__dirname,'..','live','index.html');const html=fs.readFileSync(src,'utf8');
const CASES=[['গ্রামীণফোন','company-gp'],['গ্রামীণ ফোন','company-gp'],['জিপি','company-gp'],['জি পি','company-gp'],['G P','company-gp'],['grameenphone','company-gp'],['Grameen phone share','company-gp'],
 ['স্কয়ার ফার্মা','company-squrpharma'],['square pharma','company-squrpharma'],['সোনা','inst-xauusd'],['গোল্ডের দাম','inst-xauusd'],['gold price','inst-xauusd'],['বিটকয়েন','inst-btcusd'],['bitcoin','inst-btcusd'],
 ['ইথেরিয়াম','inst-ethusd'],['ইউরো','inst-eurusd'],['ব্র্যাক ব্যাংক','company-bracbank'],['brac bank','company-bracbank'],['রবি','company-robi'],['ওয়ালটন','company-waltonhil'],['বেক্সিমকো','company-beximco'],
 ['অ্যাপল','us-aapl'],['apple','us-aapl'],['টেসলা','us-tsla'],['ডিভিডেন্ড ক্যালকুলেটর','calculators'],['ক্যালকুলেটর','calculators'],['খবর','news'],['পোর্টফোলিও','portfolio'],['learn','learn'],['শেয়ারবাজার','dse']];
const extra=(process.env.EXTRA_CODES||'').split(',').filter(Boolean);
const SENTENCES=[['জিপির ডিভিডেন্ড কত','company-gp','cf-div'],['গ্রামীণফোনের চার্ট দেখাও','company-gp','cf-tech'],['স্কয়ার ফার্মার শেয়ারহোল্ডিং','company-squrpharma','cf-share'],
 ['ব্র্যাক ব্যাংকের খবর','company-bracbank','cf-events'],['what is the dividend of grameenphone','company-gp','cf-div'],['show me robi chart','company-robi','cf-tech'],
 ['GP er PE ratio','company-gp','cf-ratio'],['জিপির দাম কত','company-gp',null],['সোনার দাম কত','inst-xauusd',null],['ডিভিডেন্ড','calculators',null],['খবর দেখাও','news',null]];
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1280,height:900}});const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.addInitScript(()=>{class FakeRec{constructor(){this.lang='';}start(){window.__recStarted=this.lang;setTimeout(()=>{const say=window.__say||[];const r=say.map(t=>({transcript:t,confidence:.9}));r.isFinal=true;
   this.onresult&&this.onresult({results:[r]});this.onend&&this.onend()},50)}abort(){}stop(){}};for(const n of ['SpeechRecognition','webkitSpeechRecognition'])Object.defineProperty(window,n,{value:window.__noSR?undefined:FakeRec,configurable:true,writable:true})});
 await p.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local')){const pth=decodeURIComponent(new URL(u).pathname);if((pth.startsWith('/dse/')||/^\/(data|candles|health)\.json$/.test(pth))){const fp=path.join(path.dirname(src),pth);return fs.existsSync(fp)?r.fulfill({body:fs.readFileSync(fp),contentType:'application/json'}):r.fulfill({status:404,body:''})}return r.fulfill({body:html,contentType:'text/html; charset=utf-8'})}return r.abort()});
 await p.goto('http://proto.local/');await p.evaluate(()=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_micIntro','true')});await p.reload();await p.waitForTimeout(300);
 // only phrases whose target exists in this build (the offline test data has a few companies)
 const res=await p.evaluate(cs=>{const have=new Set(searchIndex().map(e=>e.route));return cs.filter(([,w])=>have.has(w)).map(([q,want])=>{const r=smartSearch(q);return [q,want,r.length?r[0].e.route:null,r.length?+r[0].sc.toFixed(2):0]})},CASES);
 const wrong=res.filter(r=>r[1]!==r[2]);
 const sres=await p.evaluate(cs=>{const have=new Set(searchIndex().map(e=>e.route));return cs.filter(([,w])=>have.has(w)).map(([q,want,sec])=>{const r=smartSearch(q)[0];return [q,want,sec,r&&r.e.route,r&&r.section?r.section.id:null]})},SENTENCES);
 const swrong=sres.filter(r=>r[1]!==r[3]||r[2]!==r[4]);wrong.push(...swrong);
 // a sentence result opens the company page at the asked-for section
 const jump=await p.evaluate(()=>{const a=document.createElement('div');a.className='sresults';a.innerHTML=searchResultsHtml(smartSearch('জিপির ডিভিডেন্ড কত'));document.body.appendChild(a);a.querySelector('a').click();return location.hash});
 await p.waitForTimeout(1200);const jumped=await p.evaluate(()=>{const el=document.getElementById('cf-div');return el?Math.round(el.getBoundingClientRect().top):'no section'});
 // every DSE company should be found by its own code and its own name
 const all=await p.evaluate(()=>{const bad=[];Object.entries(CO).forEach(([c,o])=>{const r1=smartSearch(c)[0],r2=o.name&&o.name!==c?smartSearch(o.name)[0]:r1;
   if(!r1||r1.e.route!=='company-'+c.toLowerCase())bad.push('code '+c);if(!r2||!r2.e.route.startsWith('company-'))bad.push('name '+o.name)});return [Object.keys(CO).length,bad.slice(0,10),bad.length]});
 // voice panel with a simulated recogniser (first alternative is noisy, the second is right)
 await p.evaluate(()=>{window.__say=['গ্রামীন ফন','গ্রামীণফোন']});await p.click('#vsBtn');await p.waitForTimeout(300);
 const voice=await p.evaluate(()=>({lang:window.__recStarted,heard:document.querySelector('#vsHeard').textContent,first:(document.querySelector('#vsResults a b')||{}).textContent}));
 await p.click('#vsResults a');await p.waitForTimeout(400);voice.after=await p.evaluate(()=>location.hash+' modal:'+!!document.querySelector('.vs-modal'));
 await p.evaluate(()=>{window.__say=['dividend calculator']});await p.click('#vsBtn');await p.waitForTimeout(200);await p.click('[data-vlang="en-US"]');await p.waitForTimeout(300);
 voice.en=await p.evaluate(()=>[window.__recStarted,(document.querySelector('#vsResults a b')||{}).textContent]);
 // the typed search box uses the same matcher and escapes names
 await p.click('[data-close]');await p.fill('#q','সোনা');await p.waitForTimeout(100);voice.typed=await p.evaluate(()=>(document.querySelector('#sres a b')||{}).textContent);
 console.log(JSON.stringify({cases:res.length,sentences:sres.length,jump,jumped,wrong,companies:all,voice}),'errors',errs);
 // a browser without speech recognition shows an explanation instead of failing
 const p2=await b.newPage();await p2.addInitScript(()=>{for(const n of ['SpeechRecognition','webkitSpeechRecognition'])Object.defineProperty(window,n,{value:undefined,configurable:true,writable:true})});
 await p2.route('**/*',r=>{const u=r.request().url();if(u.startsWith('http://proto.local'))return r.fulfill({body:html,contentType:'text/html; charset=utf-8'});return r.abort()});
 await p2.goto('http://proto.local/');await p2.evaluate(()=>localStorage.setItem('ps_consent','false'));await p2.reload();await p2.waitForTimeout(200);await p2.click('#vsBtn');await p2.waitForTimeout(200);
 console.log('unsupported:',await p2.evaluate(()=>(document.querySelector('.modal p')||{}).textContent.slice(0,60)));
 await b.close();if(wrong.length||all[2])console.log('errors ["wrong first result: '+JSON.stringify(wrong).replace(/"/g,"'")+' companies: '+JSON.stringify(all[1]).replace(/"/g,"'")+'"]');
 process.exit(wrong.length||all[2]||errs.length||(typeof jumped!=='number')?1:0)})();
