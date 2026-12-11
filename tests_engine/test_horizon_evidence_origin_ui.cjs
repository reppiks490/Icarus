'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../icarus_engine/experience-ui.js'),'utf8');
const marker='/* ICARUS Horizon: read-only, source-qualified frozen research receipt observer.';
assert(source.includes(marker),'native experience file is missing the provenance integration');
const sandbox={module:{exports:{}},TextEncoder,crypto:crypto.webcrypto};
vm.runInNewContext(source.slice(source.indexOf(marker)),sandbox,{filename:'experience-ui.js:origin'});
const api=sandbox.module.exports;
const hex=value=>crypto.createHash('sha256').update(JSON.stringify(value, Object.keys(value).sort())).digest('hex');
const canonical=(obj)=>JSON.stringify(sort(obj));
function sort(v){if(Array.isArray(v))return v.map(sort);if(v && typeof v==='object')return Object.fromEntries(Object.keys(v).sort().map(k=>[k,sort(v[k])]));return v;}
const digest=obj=>crypto.createHash('sha256').update(canonical(obj)).digest('hex');
function fixture(){
  const exp={schema:'icarus-blackbox-transfer-v1', evidence_grade:'SYNTHETIC_FIXTURE',execution_authorized:false,production_decision_authorized:false,threshold:3,score_decimal_places:12};
  exp.receipt_id='703e6d52a6d31404803405d9f3d1e41f220a06f95e91102ef9c59512c68ddf0b';
  const h={schema:'icarus-blackbox-horizon-v1', evidence_grade:'SYNTHETIC_FIXTURE', research_active:false,execution_authorized:false,production_decision_authorized:false,source_transfer:{parent_receipt_id:exp.receipt_id,nominal_cases:12,families:5},paired:{status:'AMBIGUOUS',lower:'-1/4',upper:'1/4'},application_status:'CANDIDATE_CALLABLES_NOT_NATIVE_CONSUMERS'};
  h.receipt_id='5f9f76559e3d4d082f7d7f26b4850992e701b009b1211f73c708e5dcf73b5777';
  return {status:'AVAILABLE',authority:'READ_ONLY_RESEARCH_OBSERVABILITY',research_active:false,execution_authorized:false,production_decision_authorized:false,experiment:exp,horizon:{status:'AVAILABLE',receipt:h,execution_authorized:false,production_decision_authorized:false}};
}
const cryptoHost={crypto:crypto.webcrypto,TextEncoder};
test('recognizes only complete native pinned read-only research chain, with synthetic grade not linkage',async()=>{
 const x=await api.validateResearchSnapshot(fixture(),cryptoHost);
 assert.equal(x.status,'FROZEN_RECEIPT_VERIFIED');
 assert.equal(x.linkage,'UNLINKED_OBSERVATION');
 assert.equal(x.evidence_grade,'SYNTHETIC_FIXTURE');
 assert.equal(x.parent_receipt_id,fixture().experiment.receipt_id);
 assert.equal(x.execution_authorized,false);
 assert.equal(x.production_decision_authorized,false);
 assert.equal(x.families,5);
 assert.equal(x.paired_status,'AMBIGUOUS');
});
test('a forged parent or mutated receipt is never accepted',async()=>{
 for(const mutation of [
  s=>{s.horizon.receipt.source_transfer.parent_receipt_id='f'.repeat(64);},
  s=>{s.horizon.receipt.paired.upper='1';},
  s=>{s.experiment.receipt_id='0'.repeat(64);},
  s=>{s.horizon.status='UNAVAILABLE';},
  s=>{s.status='UNAVAILABLE';},
  s=>{s.horizon.receipt.execution_authorized=true;},
  s=>{s.authority='ORDER_EXECUTION';},
  s=>{s.horizon.receipt.evidence_grade='LIVE_TRADING';},
  s=>{s.horizon.receipt.schema='unknown-schema';},
  s=>{s.horizon.receipt.research_active=true;},
 ]){const s=fixture();mutation(s);assert.equal((await api.validateResearchSnapshot(s,cryptoHost)).status,'UNAVAILABLE');}
});
test('missing crypto, unbounded or malformed receipt fails closed',async()=>{
 assert.equal((await api.validateResearchSnapshot(fixture(),{})).status,'UNAVAILABLE');
 assert.equal((await api.validateResearchSnapshot(null,cryptoHost)).status,'UNAVAILABLE');
 let s=fixture();s.horizon.receipt.flood='x'.repeat(70000);
 assert.equal((await api.validateResearchSnapshot(s,cryptoHost)).status,'UNAVAILABLE');
});
test('native inspector requests only the existing authenticated owner-only GET route',async()=>{
 const seen=[];
 const host=api.makeController({load:async (path)=>{seen.push(path);return fixture();},cryptoHost});
 const r=await host.verify({workspace:'main',epoch:'epoch-A',revision:'4',cursor:1700000000});
 assert.equal(r.status,'FROZEN_RECEIPT_VERIFIED');
 assert.deepEqual(seen,['/api/blackbox-research']);
 assert.equal(host.state().status,'FROZEN_RECEIPT_VERIFIED');
});
test('new selection or epoch change defeats an in-flight verified source',async()=>{
 let finish;
 const h=api.makeController({load:()=>new Promise(resolve=>finish=resolve),cryptoHost});
 const first=h.verify({workspace:'main',epoch:'epoch-A',revision:'4',cursor:10});
 h.invalidate();finish(fixture());assert.equal((await first).status,'STALE_REQUEST');
 assert.equal(h.state().status,'UNLINKED_OBSERVATION');
 const second=h.verify({workspace:'cc1',epoch:'epoch-B',revision:'4',cursor:10});
 h.reset();finish(fixture());assert.equal((await second).status,'STALE_REQUEST');
 assert.equal(h.state().status,'UNLINKED_OBSERVATION');
});
test('a failed or unavailable owner request cannot leave a previously verified receipt visible',async()=>{
 let responses=[fixture(),new Error('unauthorized'),{status:'UNAVAILABLE'}];
 const h=api.makeController({load:async()=>{let value=responses.shift();if(value instanceof Error)throw value;return value;},cryptoHost});
 const o={workspace:'main',epoch:'test',revision:'1',cursor:10};
 assert.equal((await h.verify(o)).status,'FROZEN_RECEIPT_VERIFIED');
 assert.equal((await h.verify(o)).status,'UNAVAILABLE');
 assert.equal(h.state().status,'UNAVAILABLE');
 assert.equal((await h.verify(o)).status,'UNAVAILABLE');
});
test('native integration installs on existing Horizon card without authorizing historical link',async()=>{
 const textNodes=[];const panel={isConnected:true,appendChild(node){textNodes.push(node);}};
 const doc={listeners:{},querySelector(selector){return selector==='#hzObservationPanel'?panel:null;},createElement(tag){return {tagName:tag,children:[],setAttribute(){},append(...xs){this.children.push(...xs);},addEventListener(type,fn){this['on'+type]=fn;},className:'',textContent:'',disabled:false};},addEventListener(type,fn){this.listeners[type]=fn;}};
 const horizon={getState:()=>({workspace:'main',epoch:'epoch-A',revision:'2',selectedTs:10,sampleCount:1})};
 const host={document:doc,crypto:crypto.webcrypto,TextEncoder,IcarusHorizon:horizon,IcarusClient:{shared:async()=>fixture()},IcarusExperience:{init(){},update(){},chart(){}},addEventListener(){}};
 assert.equal(api.install(host),true);
 host.IcarusExperience.update({equity_series:[{ts:10,equity:100}]},'overview');
 assert.equal(textNodes.length,1);
 const visible=JSON.stringify(textNodes[0]);
 assert.match(visible,/Verify frozen source/);
 assert.match(visible,/Unlinked to observation/);
 assert.equal(typeof doc.listeners['icarus:horizon-selection'],'function');
});
test('self-rehashed but unknown original release cannot impersonate pinned Blackbox parent', async () => {
  const fake=fixture(); // cryptographically self-consistent Horizon child, wrong original Blackbox pin.
  fake.experiment.receipt_id='f'.repeat(64);
  fake.horizon.receipt.source_transfer.parent_receipt_id=fake.experiment.receipt_id;
  fake.horizon.receipt.receipt_id=digest(Object.fromEntries(Object.entries(fake.horizon.receipt).filter(([k])=>k!=='receipt_id')));
  assert.equal((await api.validateResearchSnapshot(fake,cryptoHost)).status,'UNAVAILABLE');
});

test('accepts the actual backend-pinned Python receipt IDs despite JSON float typing',async()=>{
 const x=fixture();
 x.experiment.threshold=3; // Python's original 3.0 loses float typing in browser JSON.
 x.experiment.score_decimal_places=12;
 x.experiment.receipt_id='703e6d52a6d31404803405d9f3d1e41f220a06f95e91102ef9c59512c68ddf0b';
 x.horizon.receipt.source_transfer.parent_receipt_id=x.experiment.receipt_id;
 x.horizon.receipt.receipt_id='5f9f76559e3d4d082f7d7f26b4850992e701b009b1211f73c708e5dcf73b5777';
 assert.equal((await api.validateResearchSnapshot(x,cryptoHost)).status,'FROZEN_RECEIPT_VERIFIED');
});

test('clicking native evidence verification uses owner-authenticated transport and updates the visible status', async()=>{
 const calls=[];
 const panel={children:[],appendChild(node){this.children.push(node);node.parentElement=this;node.isConnected=true;}};
 const doc={listeners:{},querySelector(sel){return sel==='#hzObservationPanel'?panel:null;},
   createElement(tag){return {tagName:tag,children:[],setAttribute(){},append(...xs){this.children.push(...xs);},addEventListener(type,fn){this['on'+type]=fn;},textContent:'',isConnected:true};},
   addEventListener(type,fn){this.listeners[type]=fn;}};
 const s={workspace:'main',epoch:'epoch1',revision:'1',selectedTs:10,sampleCount:1};
 const host={document:doc,crypto:crypto.webcrypto,TextEncoder,
   IcarusHorizon:{getState:()=>s},IcarusClient:{shared:async path=>{calls.push(path);return fixture();}},
   IcarusExperience:{update(){},init(){},chart(){}},addEventListener(){}};
 assert.equal(api.install(host),true);
 host.IcarusExperience.update({},'overview');
 const section=panel.children[0];const button=section.children.find(x=>x.tagName==='button');
 assert(button);
 const result=button.onclick();
 if(result?.then) await result; else await new Promise(resolve=>setImmediate(resolve));
 assert.deepEqual(calls,['/api/blackbox-research']);
 assert.match(section.children[2].textContent,/Verified frozen research receipt/);
 assert.match(section.children[3].textContent,/Unlinked to observation/);
});

test('the native Horizon script embeds the exact verified origin adapter', t=>{
 const fs=require('node:fs'), path=require('node:path');
 const sourcePath=path.join(__dirname,'../icarus_engine/experience-ui.js');
 if(!fs.existsSync(sourcePath))return t.skip('full native checkout unavailable in isolated module tree');
 const source=fs.readFileSync(sourcePath,'utf8');
 const marker='/* ICARUS Horizon: read-only, source-qualified frozen research receipt observer.';
 assert.equal(source.includes(marker),true);
 const inlined=source.slice(source.lastIndexOf(marker)).trim();
 const standAlone=fs.readFileSync(path.join(__dirname,'../icarus_engine/horizon-evidence-origin-ui.js'),'utf8').trim();
 assert.equal(inlined,standAlone);
 assert.match(source,/window\.IcarusHorizon\s*=\s*api/);
});

test('native shared client routes the owner research receipt without CC fallback or writes',async t=>{
 const fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
 const sourcePath=path.join(__dirname,'../icarus_engine/workspace-client.js');
 if(!fs.existsSync(sourcePath))return t.skip('full native checkout unavailable in isolated module tree');
 const sandbox={URL, Headers, Response, Blob, AbortController, setTimeout, clearTimeout};
 vm.runInNewContext(fs.readFileSync(sourcePath,'utf8'),sandbox);
 for(const scope of ['main','cc1','cc2','cc3','cc4']){
   const calls=[];
   const client=sandbox.IcarusWorkspaceClient.create({id:scope},{origin:'http://localhost:8791',token:()=> 'test-token',
     fetch: async (url, options)=>{
       calls.push({path:new URL(url).pathname,method:options.method,auth:new Headers(options.headers).get('Authorization'),workspace:new Headers(options.headers).get('X-Icarus-Workspace')});
       return new Response(JSON.stringify(fixture()),{status:200,headers:{'Content-Type':'application/json'}});
     }, timeoutMs:1000});
   const result=await client.shared('/api/blackbox-research');
   assert.equal(result.status,'AVAILABLE');
   assert.equal(calls.length,1);
   assert.equal(calls[0].path,'/api/blackbox-research');
   assert.equal(calls[0].method,'GET');
   assert.equal(calls[0].auth,'Bearer test-token');
   assert.equal(calls[0].workspace,scope);
   client.close();
 }
});

test('credential-save interaction and cross-tab token changes invalidate displayed qualification', async()=>{
 const panel={children:[],appendChild(n){n.parentElement=this;n.isConnected=true;this.children.push(n);}};
 const doc={listeners:{},querySelector(sel){return sel==='#hzObservationPanel'?panel:null;},
  createElement(tag){return {tagName:tag,children:[],setAttribute(){},append(...xs){this.children.push(...xs);},addEventListener(k,fn){this['on'+k]=fn;},textContent:'',isConnected:true};},
  addEventListener(k,fn){this.listeners[k]=fn;}};
 const handlers={};
 const h={document:doc,crypto:crypto.webcrypto,TextEncoder,IcarusHorizon:{getState:()=>({workspace:'main',epoch:'e1',revision:'r1',selectedTs:20})},
   IcarusClient:{shared:async()=>fixture()},IcarusExperience:{update(){},init(){},chart(){}},addEventListener(k,fn){handlers[k]=fn;}};
 api.install(h);h.IcarusExperience.update({},'overview');
 const section=panel.children[0],button=section.children.find(x=>x.tagName==='button');
 await button.onclick();assert.match(section.children[2].textContent,/Verified frozen/);
 doc.listeners.click({target:{closest(selector){return selector==='#saveTok'?{}:null;}}});
 assert.match(section.children[2].textContent,/Unlinked to observation/);
 await button.onclick();assert.match(section.children[2].textContent,/Verified frozen/);
 handlers.storage({key:'icarus-engine-token'});
 assert.match(section.children[2].textContent,/Unlinked to observation/);
});
