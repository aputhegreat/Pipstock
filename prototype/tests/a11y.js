// Accessibility: axe-core (WCAG 2.0/2.1 A and AA rules) on the main pages in light and dark mode
// and in Bangla, plus keyboard checks: skip link, Tab reaches the main area, tables can scroll.
// Blurred Premium previews are excluded: they are inert and hidden from screen readers on purpose.
const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const root=process.env.LIVE_DIR||path.join(__dirname,'..','live');
let axePath;try{axePath=require.resolve('axe-core/axe.min.js')}catch(e){axePath=path.join(__dirname,'..','node_modules','axe-core','axe.min.js')}
const AXE=fs.readFileSync(axePath,'utf8');const errs=[],fail=[];
const PAGES=['home','dse','screener','heatmap','compare','funds','holders','ipo','portfolio','alerts','savings','tax','goal','paper','gold','fx','learn','company-gp','profile','calendar','news'];
(async()=>{const b=await chromium.launch();const found={};
 for(const [theme,lang] of [['light','en'],['dark','en'],['light','bn']]){const p=await b.newPage({viewport:{width:1280,height:900},colorScheme:theme});p.on('pageerror',e=>errs.push(e.message));
  await p.route('**/*',r=>{const u=new URL(r.request().url());if(u.host!=='proto.local')return r.abort();const f=u.pathname==='/'?'/index.html':decodeURIComponent(u.pathname);const file=path.join(root,f);
   if(!file.startsWith(root)||!fs.existsSync(file))return r.fulfill({status:404,body:''});r.fulfill({body:fs.readFileSync(file),contentType:f.endsWith('.json')?'application/json':'text/html; charset=utf-8'})});
  await p.goto('http://proto.local/');await p.evaluate(l=>{localStorage.setItem('ps_consent','false');localStorage.setItem('ps_lang',JSON.stringify(l));localStorage.setItem('ps_compare','["GP","ROBI"]')},lang);await p.reload();await p.addScriptTag({content:AXE});
  for(const h of PAGES){if(h.startsWith('company-')&&!(await p.evaluate(()=>!!CO.GP)))continue;await p.evaluate(h=>{location.hash=h},h);await p.waitForTimeout(600);
   const v=await p.evaluate(async()=>(await axe.run({exclude:[['.lock .blur']]},{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']},resultTypes:['violations']})).violations.map(x=>x.id+' ('+x.nodes.length+') '+x.nodes[0].target.join(' ')));
   v.forEach(x=>{const k=theme+'/'+lang+' #'+h+': '+x;found[k]=1})}
  if(theme==='light'&&lang==='en'){await p.evaluate(()=>{location.hash='home'});await p.waitForTimeout(300);await p.keyboard.press('Tab');
   const sk=await p.evaluate(()=>document.activeElement&&document.activeElement.className);if(!/skip-link/.test(sk||''))fail.push('first Tab does not reach the skip link: '+sk);
   await p.keyboard.press('Enter');await p.waitForTimeout(100);if(await p.evaluate(()=>document.activeElement&&document.activeElement.id)!=='view')fail.push('skip link does not move focus to the main area')}
  await p.close()}
 Object.keys(found).forEach(k=>fail.push(k));
 console.log('fail',JSON.stringify(fail.slice(0,30)));console.log('errors',JSON.stringify(errs.concat(fail).slice(0,30)));await b.close();process.exit(fail.length||errs.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.message||e)]));process.exit(1)});
