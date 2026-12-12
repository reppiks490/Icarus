import test from 'node:test';
import assert from 'node:assert/strict';
import {startPopup} from '../popup.mjs';

const HEALTH={ok:true,gateway:'icarus-mobile',api_version:1,execution_mutations:false,capabilities:['pairing','rotating_sessions'],upstream_ok:true};
const NOW=1000000;
const SESSION={origin:'http://127.0.0.1:8792',device_id:'obs-1',refresh_token:'r1',session_token:'t1',session_expires_at:NOW/1000+900};
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{'content-type':'application/json'}});
class El{
 constructor(){this.textContent='';this.value='';this.disabled=false;this.hidden=false;this.dataset={};this.listeners={};this.children=[];}
 addEventListener(type,fn){this.listeners[type]=fn;}
 click(){this.listeners.click?.({preventDefault(){}});}
 append(...x){this.children.push(...x)}
 replaceChildren(...x){this.children=[...x]}
}
function harness({restored,health=HEALTH}={}){
 const all=new Map();const doc={getElementById(id){if(!all.has(id))all.set(id,new El());return all.get(id);},createElement(){return new El();}};
 const saved=restored?{exosphereSession:{...restored}}:{};
 const storage={get:async k=>({[k]:saved[k]}),set:async o=>Object.assign(saved,o),remove:async k=>{delete saved[k]}};
 const events=[];
 const browser={storage:{session:storage},permissions:{request(args){events.push('permission');return Promise.resolve(true)},contains:async()=>true,remove:async()=>true}};
 const fetchImpl=async(url,opts)=>{
   const path=new URL(url).pathname;
   events.push(path);
   if(path==='/healthz')return json(health);
   if(path==='/v1/observe/pair')return json(SESSION,201);
   if(path==='/v1/snapshot')return json({cursor:'fixture',generated_at:NOW/1000,status:{assets:[{symbol:'MNQ',warm:true}]},audit:{status:'ready'}});
   if(path==='/v1/revoke')return json({ok:true,revoked:true});
   if(path==='/v1/session')return json(SESSION);
   throw new Error('UNEXPECTED NETWORK ROUTE');
 };
 return {doc,e:id=>doc.getElementById(id),saved,browser,fetchImpl,events};
}
async function until(predicate,max=30){for(let i=0;i<max;i++){if(predicate())return;await new Promise(r=>setImmediate(r));}throw new Error('condition not reached');}
test('manual connect requests permission first and uses only observer APIs, then revokes',async()=>{
 const h=harness();startPopup({doc:h.doc,browser:h.browser,fetchImpl:h.fetchImpl,clock:()=>NOW});
 h.e('gateway-origin').value='http://127.0.0.1:8792';
 h.e('pairing-secret').value='long-observation-pairing-secret';
 h.e('connect').click();
 await until(()=>h.e('mode-pill').textContent==='OBSERVING');
 assert.equal(h.e('pairing-secret').value,'');
 assert.deepEqual(h.events.slice(0,4),['permission','/healthz','/v1/observe/pair','/v1/snapshot']);
 assert.equal(h.e('asset-count').textContent,'01');
 assert.ok(h.saved.exosphereSession);
 h.e('disconnect').click();
 await until(()=>h.e('mode-pill').textContent==='DISCONNECTED');
 assert.ok(h.events.includes('/v1/revoke'));
 assert.equal(h.saved.exosphereSession,undefined);
});
test('demo mode never contacts network and is clearly labelled synthetic',async()=>{
 const h=harness();startPopup({doc:h.doc,browser:h.browser,fetchImpl:h.fetchImpl,clock:()=>NOW});
 h.e('demo').click();
 assert.equal(h.e('mode-pill').textContent,'DEMO / SYNTHETIC');
 assert.match(h.e('source-label').textContent,/SYNTHETIC/);
 assert.equal(h.events.length,0);
 h.e('disconnect').click();
 assert.equal(h.e('mode-pill').textContent,'DISCONNECTED');
});
test('restored session must reverify gateway health before disclosing bearer token',async()=>{
 const h=harness({restored:SESSION,health:{...HEALTH,execution_mutations:true}});
 startPopup({doc:h.doc,browser:h.browser,fetchImpl:h.fetchImpl,clock:()=>NOW});
 await until(()=>h.e('status-line').textContent.includes('Pair again'));
 assert.ok(h.events.includes('/healthz'));
 assert.equal(h.events.includes('/v1/snapshot'),false);
 assert.equal(h.saved.exosphereSession,undefined);
});
test('disconnect shares an in-flight one-use refresh and confirms revocation',async()=>{
  const h=harness({restored:{...SESSION,session_expires_at:NOW/1000+20}});
  const rotated={...SESSION,refresh_token:'rotated-refresh',session_token:'rotated-session'};
  let release;
  let refreshCalls=0;
  const requests=[];
  const wrapped=async(url,opts)=>{
    const path=new URL(url).pathname;
    requests.push(path);
    if(path==='/v1/session'){
      refreshCalls++;
      if(refreshCalls>1)return json({detail:'refresh credential already used'},401);
      return new Promise(resolve=>{release=()=>resolve(json(rotated));});
    }
    if(path==='/v1/revoke'){
      assert.equal(opts.headers.Authorization,`Bearer ${rotated.session_token}`);
    }
    return h.fetchImpl(url,opts);
  };
  startPopup({doc:h.doc,browser:h.browser,fetchImpl:wrapped,clock:()=>NOW});
  await until(()=>typeof release==='function');
  h.e('disconnect').click();
  release();
  await until(()=>h.e('mode-pill').textContent==='DISCONNECTED');
  assert.equal(h.e('status-line').textContent,'Disconnected. Gateway confirmed device revocation.');
  assert.deepEqual(requests,['/healthz','/v1/session','/v1/revoke']);
  assert.equal(h.saved.exosphereSession,undefined);
});
test('late snapshot from a revoked observer cannot overwrite a newly paired device',async()=>{
  const h=harness({restored:SESSION});
  let resolveOld;
  const newSession={...SESSION,device_id:'obs-2',refresh_token:'r-new',session_token:'t-new'};
  const wrapped=async(url,opts)=>{
    const path=new URL(url).pathname;
    if(path==='/v1/snapshot' && opts.headers.Authorization===`Bearer ${SESSION.session_token}`){
      return new Promise(resolve=>{resolveOld=resolve;});
    }
    if(path==='/v1/observe/pair')return json(newSession,201);
    return h.fetchImpl(url,opts);
  };
  startPopup({doc:h.doc,browser:h.browser,fetchImpl:wrapped,clock:()=>NOW});
  await until(()=>typeof resolveOld==='function');
  h.e('disconnect').click();
  await until(()=>h.e('mode-pill').textContent==='DISCONNECTED');
  h.e('gateway-origin').value='http://127.0.0.1:8792';
  h.e('pairing-secret').value='long-observation-pairing-secret';
  h.e('connect').click();
  await until(()=>h.e('mode-pill').textContent==='OBSERVING');
  resolveOld(json({cursor:'revoked-browser',generated_at:NOW/1000,status:{assets:[]}}));
  await new Promise(r=>setTimeout(r,20));
  assert.equal(h.saved.exosphereSession.device_id,'obs-2');
  assert.match(h.e('source-label').textContent,/SOURCE \/ GATEWAY · fixture/);
  h.e('disconnect').click();
  await until(()=>h.e('mode-pill').textContent==='DISCONNECTED');
});
test('late gateway health check cannot overwrite user-selected synthetic demo',async()=>{
  const h=harness({restored:SESSION});
  let resolveHealth;
  const wrapped=async(url,opts)=>{
    if(new URL(url).pathname==='/healthz')return new Promise(resolve=>{resolveHealth=resolve;});
    return h.fetchImpl(url,opts);
  };
  startPopup({doc:h.doc,browser:h.browser,fetchImpl:wrapped,clock:()=>NOW});
  await until(()=>typeof resolveHealth==='function');
  h.e('demo').click();
  assert.equal(h.e('mode-pill').textContent,'DEMO / SYNTHETIC');
  resolveHealth(json(HEALTH));
  await new Promise(resolve=>setTimeout(resolve,20));
  assert.equal(h.e('mode-pill').textContent,'DEMO / SYNTHETIC');
  assert.match(h.e('source-label').textContent,/SYNTHETIC/);
  assert.equal(h.events.includes('/v1/snapshot'),false);
  h.e('disconnect').click();
});
