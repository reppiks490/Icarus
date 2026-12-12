import test from 'node:test';
import assert from 'node:assert/strict';
import { GatewayClient, SessionMemoryStore } from '../src/gateway.mjs';

const HEALTH={ok:true,gateway:'icarus-mobile',api_version:1,execution_mutations:false,capabilities:['pairing','rotating_sessions'],upstream_ok:true};
const SESS={device_id:'device-1',refresh_token:'rotating-token',session_token:'signed-session',session_expires_at:1900};
const json=(object,status=200,headers={})=>new Response(JSON.stringify(object),{status,headers:{'Content-Type':'application/json',...headers}});
const make=(response, options={})=>{
  const requests=[];
  const fetchImpl=async (url,opts)=>{requests.push({url,opts});return typeof response==='function'?response(url,opts):response;};
  return {client:new GatewayClient({origin:'https://icanary.example.test:443',fetchImpl,clock:()=>1000,timeoutMs:5000,...options}),requests};
};

test('health probes only /healthz with credential-less no-redirect no-cache request',async()=>{
  const {client,requests}=make(json(HEALTH));
  assert.equal((await client.health()).execution_mutations,false);
  assert.equal(requests[0].url,'https://icanary.example.test/healthz');
  assert.equal(requests[0].opts.credentials,'omit');
  assert.equal(requests[0].opts.cache,'no-store');
  assert.equal(requests[0].opts.redirect,'error');
  assert.equal(requests[0].opts.referrerPolicy,'no-referrer');
  assert.equal(requests[0].opts.headers.Authorization,undefined);
});
test('invokes browser fetch without a GatewayClient receiver',async()=>{
  const fetchImpl=async function(){
    assert.equal(this,undefined);
    return json(HEALTH);
  };
  const client=new GatewayClient({origin:'http://127.0.0.1:8792',fetchImpl});
  assert.deepEqual(await client.health(),HEALTH);
});
test('rejects unsafe gateway health without issuing pairing request',async()=>{
  const {client,requests}=make(json({...HEALTH,execution_mutations:true}));
  await assert.rejects(client.health(),/not a verified read-only gateway/);
  assert.equal(requests.length,1);
});
test('pairs as observer only, and never puts secret into URL or store',async()=>{
  const {client,requests}=make(json(SESS,201));
  assert.deepEqual(await client.pair('this-is-a-long-pairing-secret'),SESS);
  assert.equal(requests[0].url,'https://icanary.example.test/v1/observe/pair');
  assert.equal(requests[0].opts.method,'POST');
  assert.deepEqual(JSON.parse(requests[0].opts.body),{pairing_secret:'this-is-a-long-pairing-secret',device_name:'ICARUS EXOSPHERE Observer'});
  assert.equal(requests[0].url.includes('secret'),false);
});
test('rejects too-short pairing secrets without network calls',async()=>{
  const {client,requests}=make(json(SESS,201));
  await assert.rejects(client.pair('short'),/pairing secret/);
  assert.equal(requests.length,0);
});
test('snapshot and revoke operate only on fixed paths with bearer auth',async()=>{
  const {client,requests}=make((url)=>url.endsWith('/v1/revoke')?json({ok:true,revoked:true}):json({cursor:'ok'}));
  assert.deepEqual(await client.snapshot('BearerToken'),{cursor:'ok'});
  assert.equal(await client.revoke('BearerToken'),true);
  assert.deepEqual(requests.map(r=>[new URL(r.url).pathname,r.opts.method]),[['/v1/snapshot','GET'],['/v1/revoke','POST']]);
  assert.equal(requests.every(r=>r.opts.headers.Authorization==='Bearer BearerToken'),true);
  assert.equal(requests[1].opts.body,'{}');
});
test('refresh rotation requires matching device and valid new expiry',async()=>{
  const {client,requests}=make(json({...SESS,refresh_token:'new-refresh'}));
  assert.equal((await client.refresh('device-1','old-refresh')).refresh_token,'new-refresh');
  assert.deepEqual(JSON.parse(requests[0].opts.body),{device_id:'device-1',refresh_token:'old-refresh'});
  const {client:bad}=make(json({...SESS,device_id:'other-device'}));
  await assert.rejects(bad.refresh('device-1','old-refresh'),/device mismatch/);
});
test('fails closed on invalid auth, oversized body, HTML, and bad credentials',async()=>{
  for(const response of [json({detail:'SECRET_INTERNAL'},401),new Response('x'.repeat(4*1024*1024+1),{status:200,headers:{'content-type':'application/json'}}),new Response('<script>',{status:200,headers:{'content-type':'text/html'}})]) {
    const {client}=make(response); await assert.rejects(client.snapshot('TOKEN'),(e)=>{assert.equal(String(e).includes('TOKEN'),false);assert.equal(String(e).includes('SECRET_INTERNAL'),false);return true;});
  }
  const {client}=make(json({ok:true}));
  await assert.rejects(client.snapshot(''),/session token/);
  await assert.rejects(client.revoke(''),/session token/);
});
test('session store uses session-only Chrome memory storage and clears invalid entries',async()=>{
  const calls=[];const data={};
  const area={get:async(k)=>({[k]:data[k]}),set:async(v)=>{calls.push('set');Object.assign(data,v)},remove:async(k)=>{calls.push('remove');delete data[k]}};
  const store=new SessionMemoryStore(area,()=>1000);
  assert.equal(await store.load(),null);
  await store.save({origin:'https://gateway.example.test',...SESS,unexpected:'private'});
  assert.equal(data.exosphereSession.unexpected,undefined);
  assert.equal((await store.load()).device_id,'device-1');
  data.exosphereSession={origin:'http://evil.example',...SESS};
  assert.equal(await store.load(),null);
  assert.equal(data.exosphereSession,undefined);
  assert.ok(calls.includes('remove'));
});
test('network errors do not leak response, token, or secret content',async()=>{
  const {client}=make(async()=>{throw new Error('secret=raw-token-from-proxy');});
  await assert.rejects(client.snapshot('SensitiveToken'),(e)=>{
    assert.equal(e.message,'Gateway network unavailable.');return true;
  });
});
test('expired signed browser session remains refreshable via rotating refresh credential',async()=>{
  const data={};
  const area={get:async(k)=>({[k]:data[k]}),set:async(v)=>Object.assign(data,v),remove:async(k)=>{delete data[k]}};
  await new SessionMemoryStore(area,()=>1000).save({origin:'https://gateway.example.test',...SESS});
  const recovered=await new SessionMemoryStore(area,()=>2000).load();
  assert.equal(recovered.refresh_token,'rotating-token');
  assert.equal(recovered.session_expires_at,1900);
});
test('time limit also covers a stalled response body, not just initial headers',async()=>{
  let requestSignal;
  const response={ok:true,status:200,headers:new Headers({'content-type':'application/json'}),
    text:()=>new Promise((_resolve,reject)=>requestSignal.addEventListener('abort',()=>reject(new Error('aborted')),{once:true}))};
  const {client}=make(response,{timeoutMs:1000,fetchImpl:async (_url,opts)=>{requestSignal=opts.signal;return response;}});
  const sentinel=new Promise((_resolve,reject)=>setTimeout(()=>reject(new Error('body hung past timeout')),1450));
  await assert.rejects(Promise.race([client.snapshot('TOKEN'),sentinel]),/Gateway response unreadable|Gateway network unavailable/);
});
