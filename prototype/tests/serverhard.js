// Server hardening, proven with the attacks from the audit: IPv6 addresses in one /64 share limits,
// guesses at unknown names cost no KV writes, a neighbour cannot lock the owner out, pushing data
// needs paid Premium, one code cannot be taken by two accounts at the same moment, a deleted
// account's codes stay used, push keys must be real keys, wrong methods cost nothing.
const fs=require('fs');const path=require('path');const os=require('os');const crypto=require('crypto');const {execFileSync}=require('child_process');
const fail=[];const check=(ok,w)=>{if(!ok)fail.push(w)};
class KV{constructor(){this.m=new Map();this.puts=0}async get(k){await new Promise(r=>setTimeout(r,2));const v=this.m.get(k);return v&&(!v.e||v.e>Date.now())?v.v:null}async put(k,v,o){this.puts++;await new Promise(r=>setTimeout(r,2));this.m.set(k,{v:String(v),e:o&&o.expirationTtl?Date.now()+o.expirationTtl*1000:0})}async delete(k){this.m.delete(k)}}
const load=async f=>{const tmp=path.join(os.tmpdir(),'pipstock-hard-'+path.basename(path.dirname(f))+'.mjs');fs.writeFileSync(tmp,fs.readFileSync(f,'utf8'));return (await import(tmp+'?'+Date.now())).onRequest};
(async()=>{const fn=p=>path.join(__dirname,'..','functions','api',p);
 const sync=await load(fn('sync/[action].js')),push=await load(fn('push/[action].js'));
 const {privateKey,publicKey}=crypto.generateKeyPairSync('ec',{namedCurve:'P-256'});const priv=privateKey.export({type:'pkcs8',format:'der'}).toString('base64'),pub=publicKey.export({type:'spki',format:'der'}).toString('base64');
 const issue=plan=>execFileSync('python3',[path.join(__dirname,'..','..','engine','tools','license.py'),'issue','--plan',plan],{env:{...process.env,PIPSTOCK_LICENSE_KEY:priv}}).toString().trim();
 const kv=new KV(),env={SYNC:kv,LICENSE_PUB:pub,LICENSE_SETTLE_MS:30};
 const call=async(action,body,ip='1.1.1.1',method='POST',f=sync)=>{const r=await f({request:new Request('http://x/api/sync/'+action,{method,headers:{'content-type':'application/json','cf-connecting-ip':ip},body:method==='POST'?JSON.stringify(body):undefined}),env,params:{action}});return{s:r.status,j:await r.json()}};
 const ak=n=>crypto.createHash('sha256').update(n).digest('hex');
 // IPv6: one /64 is one network for the new-account limit
 let ok=0;for(let i=0;i<20;i++)if((await call('register',{user:'v6user'+i,authKey:ak('x'+i)},'2001:db8:1:1::'+i.toString(16))).s===200)ok++;
 check(ok===3,'IPv6 /64 shares the 3-a-day limit: '+ok);
 // guesses at names that do not exist write nothing
 let p0=kv.puts;for(let i=0;i<40;i++)await call('pull',{user:'ghost'+i,authKey:ak('g'+i)},'9.9.'+i+'.1');
 check(kv.puts-p0<=40,'unknown names cost at most the rate counter: '+(kv.puts-p0));
 // a neighbour on the same network cannot lock the owner out
 await call('register',{user:'owner1',authKey:ak('right')},'3.3.3.3');
 for(let i=0;i<12;i++)await call('pull',{user:'owner1',authKey:ak('wrong'+i)},'100.64.7.'+(10+i));
 check((await call('pull',{user:'owner1',authKey:ak('wrong!')},'100.64.7.50')).s===429,'guesses stopped');
 check((await call('pull',{user:'owner1',authKey:ak('right')},'100.64.7.200')).s===200,'owner still gets in from the same network');
 // storing data needs paid Premium
 check((await call('push',{user:'owner1',authKey:ak('right'),blob:'x'.repeat(1000),base:0},'3.3.3.3')).s===402,'free account cannot store data');
 // one code, two accounts, same moment: exactly one wins
 await call('register',{user:'alice9',authKey:ak('a')},'4.4.4.4');await call('register',{user:'bobby9',authKey:ak('b')},'5.5.5.5');
 const code=issue('year');const [ra,rb]=await Promise.all([call('license',{user:'alice9',authKey:ak('a'),code},'4.4.4.4'),call('license',{user:'bobby9',authKey:ak('b'),code},'5.5.5.5')]);
 const pa=(await call('plan',{user:'alice9',authKey:ak('a')},'4.4.4.4')).j.plan,pb=(await call('plan',{user:'bobby9',authKey:ak('b')},'5.5.5.5')).j.plan;
 check([ra.s,rb.s].sort().join()==='200,409'&&(!!pa)!==(!!pb),'same code at the same moment: '+ra.s+'/'+rb.s+' '+!!pa+'/'+!!pb);
 const winner=pa?'alice9':'bobby9',wk=pa?ak('a'):ak('b'),wip=pa?'4.4.4.4':'5.5.5.5';
 // with Premium, data can be stored, and storing it keeps Premium
 check((await call('push',{user:winner,authKey:wk,blob:'enc',base:0},wip)).s===200,'paid account can store data');
 check(!!(await call('plan',{user:winner,authKey:wk},wip)).j.plan,'a sync does not remove Premium');
 // a revoke (premium-admin workflow after a refund) ends Premium, and the same code cannot bring it back
 {const pl=JSON.parse(await kv.get('p:'+winner));await kv.put('p:'+winner,JSON.stringify({...pl,exp:Math.floor(Date.now()/1000),revoked:'2026-11-06'}));
  check(!(await call('plan',{user:winner,authKey:wk},wip)).j.plan,'revoked: no Premium');
  const again=await call('license',{user:winner,authKey:wk,code},wip);check(again.s===409&&!(await call('plan',{user:winner,authKey:wk},wip)).j.plan,'refunded code cannot restore Premium: '+again.s);
  const fresh=issue('month');check((await call('license',{user:winner,authKey:wk,code:fresh},wip)).s===200&&!!(await call('plan',{user:winner,authKey:wk},wip)).j.plan,'a new code after a refund works');
  const exp1=(await call('plan',{user:winner,authKey:wk},wip)).j.plan.exp;
  check((await call('license',{user:winner,authKey:wk,code},wip)).s===409&&(await call('plan',{user:winner,authKey:wk},wip)).j.plan.exp===exp1,'the refunded code stays refunded after a new purchase');
  check((await call('license',{user:winner,authKey:wk,code:fresh},wip)).s===200,'the new code entered again is fine')}
 // deleting the account: the code stays used and does not come back to a new account with the same name
 check((await call('delete',{user:winner,authKey:wk},wip)).s===200,'delete');
 await call('register',{user:winner,authKey:ak('new owner')},'6.6.6.6');
 const again=await call('license',{user:winner,authKey:ak('new owner'),code},'6.6.6.6');
 check(again.s===409&&!(await call('plan',{user:winner,authKey:ak('new owner')},'6.6.6.6')).j.plan,'new holder of a deleted name cannot reuse its code: '+again.s);
 // with the D1 database bound, one code goes to one account even when KV is slow to agree (here: KV lags by a second)
 {class D1{constructor(){this.rows=new Map()}prepare(sql){const db=this;let args=[];const o={bind:(...a)=>{args=a;return o},
   run:async()=>{await new Promise(r=>setTimeout(r,1));if(/^INSERT/.test(sql)){if(db.rows.has(args[0]))return{meta:{changes:0}};db.rows.set(args[0],{user:args[1]});return{meta:{changes:1}}}
     if(/^UPDATE/.test(sql)){for(const v of db.rows.values())if(v.user===args[0])v.user='';return{meta:{changes:1}}}return{meta:{changes:0}}},
   first:async()=>db.rows.get(args[0])||null};return o}}
  class SlowKV extends KV{async get(k){const v=await super.get(k);return k.startsWith('lic:')?null:v}}   // never sees the other region's claim in time
  const kv2=new SlowKV(),db=new D1(),env2={SYNC:kv2,LICENSE_PUB:pub,DB:db,LICENSE_SETTLE_MS:0};
  const c2=async(action,body,ip)=>{const r=await sync({request:new Request('http://x/api/sync/'+action,{method:'POST',headers:{'content-type':'application/json','cf-connecting-ip':ip},body:JSON.stringify(body)}),env:env2,params:{action}});return{s:r.status,j:await r.json()}};
  await c2('register',{user:'dora1',authKey:ak('d')},'11.0.0.1');await c2('register',{user:'evan1',authKey:ak('e')},'12.0.0.1');
  const cc=issue('year');const [x,y]=await Promise.all([c2('license',{user:'dora1',authKey:ak('d'),code:cc},'11.0.0.1'),c2('license',{user:'evan1',authKey:ak('e'),code:cc},'12.0.0.1')]);
  check([x.s,y.s].sort().join()==='200,409','D1 decides one winner even when KV cannot: '+x.s+'/'+y.s);
  const w=x.s===200?['dora1',ak('d'),'11.0.0.1']:['evan1',ak('e'),'12.0.0.1'];const e1=(await c2('plan',{user:w[0],authKey:w[1]},w[2])).j.plan.exp;
  check((await c2('license',{user:w[0],authKey:w[1],code:cc},w[2])).s===200&&(await c2('plan',{user:w[0],authKey:w[1]},w[2])).j.plan.exp===e1,'entering the won code again adds nothing')}
 // push: keys must be real; wrong methods cost no writes
 const penv={SYNC:kv};const pcall=async(action,body,method='POST')=>{const r=await push({request:new Request('http://x/api/push/'+action,{method,headers:{'content-type':'application/json','cf-connecting-ip':'7.7.7.7'},body:method==='POST'?JSON.stringify(body):undefined}),env:penv,params:{action}});return r.status};
 p0=kv.puts;check(await pcall('subscribe',null,'GET')===405&&kv.puts===p0,'wrong method costs nothing');
 const fake={endpoint:'https://fcm.googleapis.com/fcm/send/abc',keys:{p256dh:'A'.repeat(87),auth:'A'.repeat(22)}};
 check(await pcall('subscribe',{sub:fake,rules:[]})===400,'made-up push keys refused');
 const real=crypto.createECDH('prime256v1');real.generateKeys();
 const good={endpoint:'https://fcm.googleapis.com/fcm/send/def',keys:{p256dh:real.getPublicKey().toString('base64url'),auth:crypto.randomBytes(16).toString('base64url')}};
 check(await pcall('subscribe',{sub:good,rules:[]})===200,'a real subscription is kept');
 console.log('fail',JSON.stringify(fail));console.log('errors',JSON.stringify(fail));process.exit(fail.length?1:0)})().catch(e=>{console.log('errors',JSON.stringify([String(e&&e.stack||e)]));process.exit(1)});
