import {validateOrigin, permissionPattern} from './src/contracts.mjs';
import {GatewayClient, SessionMemoryStore} from './src/gateway.mjs';
import {projectSnapshot, demoSnapshot} from './src/telemetry.mjs';

const POLL_MS=10000;
const text=(doc,id,value)=>{doc.getElementById(id).textContent=String(value);};
const padded=n=>String(n).padStart(2,'0');
const unavailable={ok:false,reason:'Awaiting verified snapshot',metrics:{assets:null,warm:null,issues:null},assets:[],source:null};

export function renderObservation(view,doc=document) {
  const valid=Boolean(view?.ok===true && view.source && view.metrics && Array.isArray(view.assets));
  text(doc,'asset-count',valid?padded(view.metrics.assets):'—');
  text(doc,'warm-count',valid?padded(view.metrics.warm):'—');
  text(doc,'issue-count',valid?padded(view.metrics.issues):'—');
  text(doc,'snapshot-age',valid?`${Math.max(0,Math.round(view.source.ageSeconds))}S OLD`:'UNVERIFIED');
  text(doc,'audit-line',valid?`Audit state: ${view.audit}`:'Audit state: Unknown');
  text(doc,'source-label',valid?(view.source.kind==='synthetic'?'SOURCE / SYNTHETIC FIXTURE':`SOURCE / GATEWAY · ${view.source.cursor.slice(0,32)}`):'SOURCE / NO VERIFIED SNAPSHOT');
  const rows=[];
  if(valid){
    for(const item of view.assets){
      const tr=doc.createElement('tr');
      for(const cell of [item.symbol,item.warm,item.feed]){
        const td=doc.createElement('td');td.textContent=cell;tr.append(td);
      }
      rows.push(tr);
    }
  }
  doc.getElementById('asset-rows').replaceChildren(...rows);
}

export function startPopup({doc=document, browser=globalThis.chrome, fetchImpl=globalThis.fetch, clock=()=>Date.now()}={}) {
  const byId=id=>doc.getElementById(id);
  const status=(message,tone='normal')=>{text(doc,'status-line',message);byId('status-line').dataset.tone=tone;};
  const setMode=(mode,label)=>{byId('mode-pill').dataset.state=mode;text(doc,'mode-pill',label);};
  const showPanel=show=>{byId('connection-panel').hidden=show;byId('observation-panel').hidden=!show;};
  let client=null,active=null,store=null,timer=null,pollingRevision=null,rotating=null,busy=false,demo=false,revision=0;
  const stopTimer=()=>{if(timer!==null){clearTimeout(timer);timer=null;}};
  const schedule=()=>{stopTimer();if(active && !demo)timer=setTimeout(poll,POLL_MS);};
  const reset=(message,tone='normal')=>{
    revision++;stopTimer();active=null;client=null;rotating=null;demo=false;busy=false;
    showPanel(false);byId('connect').disabled=false;byId('demo').disabled=false;
    byId('disconnect').disabled=false;byId('refresh').disabled=false;
    setMode('offline','DISCONNECTED');renderObservation(unavailable,doc);status(message,tone);
  };
  const rotate=(session,gateway)=>{
    if(rotating?.session===session && rotating.gateway===gateway)return rotating.result;
    const result=gateway.refresh(session.device_id,session.refresh_token);
    const request={session,gateway,result};
    rotating=request;
    // Refresh tokens are used once. A concurrent disconnect must reuse this rotation.
    void result.catch(()=>{if(rotating===request)rotating=null;});
    return result;
  };
  const refreshSession=async()=>{
    if(!active || !client)throw new Error('No observation session.');
    const expected=active, expectedClient=client, expectedRevision=revision;
    if(expected.session_expires_at-clock()/1000 > 60)return expected;
    const current=()=>revision===expectedRevision && active===expected && client===expectedClient;
    const s=await rotate(expected,expectedClient);
    // A revoked or superseded observer must never repopulate the session store.
    if(!current())throw new Error('Observation session changed during refresh.');
    const next={origin:expected.origin,...s};
    await store.save(next);
    if(!current())throw new Error('Observation session changed during refresh.');
    active=next;
    rotating=null;
    return next;
  };
  async function poll(){
    stopTimer();
    if(!active || demo || pollingRevision===revision)return;
    const current=revision;
    pollingRevision=current;byId('refresh').disabled=true;
    try {
      const s=await refreshSession();
      if(current!==revision)return;
      const raw=await client.snapshot(s.session_token);
      if(current!==revision)return;
      const view=projectSnapshot(raw,clock());
      renderObservation(view,doc);
      if(view.ok){setMode('live','OBSERVING');status('Verified, recent snapshot received. Read-only access.');}
      else {setMode('fault','NO VERIFIED DATA');status(view.reason,'error');}
    }catch(err){
      if(current!==revision)return;
      renderObservation(unavailable,doc);setMode('fault','NO SIGNAL');
      if(/HTTP 401|device mismatch|Invalid gateway session|Invalid refresh/.test(String(err?.message))){
        try{await store.clear();}catch{}
        reset('Gateway session invalid or revoked. Pair again.','error');return;
      }
      status('Gateway response unavailable. Telemetry withheld; retry scheduled.','error');
    }finally{
      if(pollingRevision===current)pollingRevision=null;
      if(current===revision){
        byId('refresh').disabled=false;
        if(active)schedule();
      }
    }
  }
  function connect(){
    if(busy || active || demo || !store)return;
    let origin,permission;
    const secret=byId('pairing-secret').value;
    byId('pairing-secret').value='';
    try{
      origin=validateOrigin(byId('gateway-origin').value);
      if(secret.length<16 || secret.length>1024)throw new TypeError('Invalid pairing secret');
      // MUST be invoked synchronously from the click, before the first await.
      permission=browser.permissions.request({origins:[permissionPattern(origin)]});
    }catch{
      status('Enter a valid gateway origin and pairing secret (16+ characters).','error');return;
    }
    busy=true;byId('connect').disabled=true;byId('demo').disabled=true;
    const current=++revision;setMode('offline','PAIRING');status('Authorizing host access for this gateway only…');
    (async()=>{
      try{
        if(!await permission)throw new Error('Host permission not granted.');
        const next=new GatewayClient({origin,fetchImpl,clock:()=>clock()/1000});
        const health=await next.health();
        if(current!==revision)return;
        const session=await next.pair(secret);
        if(current!==revision)return;
        const observation={origin,...session};
        await store.save(observation);
        active=observation;
        client=next;busy=false;showPanel(true);byId('disconnect').textContent='DISCONNECT & REVOKE';
        setMode('live','CONNECTING');
        if(health.upstream_ok===false)status('Gateway authenticated; upstream engine reports unavailable.');
        else status('Observer authenticated. Awaiting trusted telemetry.');
        await poll();
      }catch(err){
        if(current!==revision)return;
        reset(String(err?.message)==='Host permission not granted.'?'Gateway permission was not granted.':'Secure observer pairing failed. Confirm gateway address and credentials.','error');
      }finally{if(current===revision){busy=false;byId('connect').disabled=false;byId('demo').disabled=false;}}
    })();
  }
  async function disconnect(){
    if(demo){reset('Synthetic demonstration closed.');return;}
    if(!active || busy)return;
    const prior=active,priorClient=client;
    // Abort current UI session immediately to prevent late in-flight results from reappearing.
    revision++;stopTimer();active=null;busy=true;byId('disconnect').disabled=true;
    status('Disconnecting; requesting gateway device revocation…');
    let revoked=false;
    try{
      let s=prior;
      if(s.session_expires_at-clock()/1000<=60){
        s={origin:prior.origin,...await rotate(prior,priorClient)};
      }
      revoked=await priorClient.revoke(s.session_token);
    }catch{revoked=false;}
    try{await store.clear();}catch{revoked=false;}
    if(revoked){
      try{await browser.permissions.remove({origins:[permissionPattern(prior.origin)]});}catch{}
      reset('Disconnected. Gateway confirmed device revocation.');
    }else reset('Disconnected locally, but server revocation is UNCONFIRMED. Revoke the browser device from gateway administration.','error');
  }
  function enterDemo(){
    if(active || busy)return;
    revision++;stopTimer();demo=true;showPanel(true);
    byId('disconnect').textContent='EXIT DEMO';byId('refresh').disabled=true;
    const now=clock();renderObservation(projectSnapshot(demoSnapshot(now),now,{kind:'synthetic'}),doc);
    setMode('demo','DEMO / SYNTHETIC');status('Synthetic fixture only. Not connected to ICARUS or any broker.');
  }
  byId('connect').addEventListener('click',connect);
  byId('demo').addEventListener('click',enterDemo);
  byId('disconnect').addEventListener('click',()=>void disconnect());
  byId('refresh').addEventListener('click',()=>void poll());
  renderObservation(unavailable,doc);setMode('offline','DISCONNECTED');
  if(!browser?.permissions?.request || !browser?.permissions?.contains || !browser?.storage?.session){
    byId('connect').disabled=true;
    status('Browser extension APIs unavailable. Load the folder as an unpacked Chromium extension.','error');
    return;
  }
  try{store=new SessionMemoryStore(browser.storage.session,()=>clock()/1000);}catch{
    byId('connect').disabled=true;status('Secure browser session memory unavailable.','error');return;
  }
  const restoreRevision=revision;
  (async()=>{
    try{
      const restored=await store.load();
      if(restoreRevision!==revision || demo || busy || active || !restored)return;
      const granted=await browser.permissions.contains({origins:[permissionPattern(restored.origin)]});
      if(restoreRevision!==revision || demo || busy || active)return;
      if(!granted){await store.clear();status('Gateway access permission was removed. Pair again.');return;}
      const recoveredClient=new GatewayClient({origin:restored.origin,fetchImpl,clock:()=>clock()/1000});
      // A remembered token must not bypass the gateway identity/read-only safety gate.
      await recoveredClient.health();
      if(restoreRevision!==revision || demo || busy || active)return;
      client=recoveredClient;
      active=restored;byId('gateway-origin').value=restored.origin;showPanel(true);
      setMode('live','RESTORING');status('Restoring browser-session observer…');
      await poll();
    }catch{
      if(restoreRevision!==revision || demo || busy || active)return;
      try{await store.clear();}catch{}
      reset('Stored session unavailable. Pair again.','error');
    }
  })();
}

if(typeof document!=='undefined')startPopup();
