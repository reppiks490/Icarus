import test from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {once} from 'node:events';
import {GatewayClient} from '../src/gateway.mjs';
import {projectSnapshot} from '../src/telemetry.mjs';

// Offline fixture mirrors the observed gateway API wire format, not its server internals.
test('end-to-end HTTP: identify -> observer pair -> snapshot -> rotate -> revoke -> deny',async()=>{
  let authorization='';
  let refresh='';
  let revoked=false;
  let mutated=false;
  let now=Math.floor(Date.now()/1000);
  const seen=[];
  const json=(res,status,payload)=>{
    res.writeHead(status,{'content-type':'application/json','cache-control':'no-store'});
    res.end(JSON.stringify(payload));
  };
  const server=createServer(async(req,res)=>{
    const path=new URL(req.url,'http://127.0.0.1').pathname;
    seen.push([req.method,path]);
    const chunks=[];
    for await(const chunk of req)chunks.push(chunk);
    let body={};try{body=JSON.parse(Buffer.concat(chunks).toString('utf8')||'{}');}catch{}
    if(path==='/healthz')return json(res,200,{ok:true,gateway:'icarus-mobile',api_version:1,
      execution_mutations:false,capabilities:['pairing','rotating_sessions'],upstream_ok:true});
    if(path==='/v1/observe/pair' && req.method==='POST'){
      if(body.pairing_secret!=='a-long-pairing-secret')return json(res,401,{detail:'unauthorized'});
      authorization='sess-original';refresh='refresh-original';revoked=false;
      return json(res,201,{device_id:'fixture-observer',refresh_token:refresh,session_token:authorization,session_expires_at:now+900});
    }
    if(path==='/v1/session' && req.method==='POST'){
      if(revoked || body.device_id!=='fixture-observer'||body.refresh_token!==refresh)return json(res,401,{detail:'unauthorized'});
      authorization='sess-rotated';refresh='refresh-rotated';
      return json(res,200,{device_id:'fixture-observer',refresh_token:refresh,session_token:authorization,session_expires_at:now+900});
    }
    if(req.headers.authorization!==`Bearer ${authorization}` || revoked)return json(res,401,{detail:'unauthorized'});
    if(path==='/v1/snapshot' && req.method==='GET')return json(res,200,{cursor:'fixture-cursor',generated_at:now,
      status:{assets:[{symbol:'MNQ',warm:true,last_error:null},{symbol:'ES',warm:false,last_error:'fixture issue'}]},audit:{status:'fixture-only'}});
    if(path==='/v1/revoke' && req.method==='POST'){revoked=true;return json(res,200,{ok:true,revoked:true});}
    if(path==='/v1/backtest')mutated=true;
    return json(res,403,{detail:'observer scope only'});
  });
  server.listen(0,'127.0.0.1');await once(server,'listening');
  const {port}=server.address();
  const client=new GatewayClient({origin:`http://127.0.0.1:${port}`,clock:()=>now});
  try{
    assert.equal((await client.health()).execution_mutations,false);
    const session=await client.pair('a-long-pairing-secret');
    assert.equal(session.device_id,'fixture-observer');
    const view=projectSnapshot(await client.snapshot(session.session_token),now*1000);
    assert.equal(view.ok,true);
    assert.deepEqual(view.metrics,{assets:2,warm:1,issues:1});
    const newer=await client.refresh(session.device_id,session.refresh_token);
    assert.notEqual(newer.refresh_token,session.refresh_token);
    await assert.rejects(client.refresh(session.device_id,session.refresh_token),/HTTP 401/);
    assert.equal(await client.revoke(newer.session_token),true);
    await assert.rejects(client.snapshot(newer.session_token),/HTTP 401/);
    await assert.rejects(client._request('/v1/backtest',{method:'POST',body:{asset:'NQ'}}),/not permitted/);
    assert.equal(mutated,false);
    assert.equal(seen.some(([,p])=>p==='/v1/pair'),false);
  }finally{server.close();await once(server,'close');}
});
