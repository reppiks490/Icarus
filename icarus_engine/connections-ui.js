/* Prop firm account monitoring. Credentials never enter the DOM after submission. */
(() => {
  'use strict';
  const root = document.querySelector('main#connections') || document.getElementById('connections');
  if (!root) return;
  const el = (tag, text, attrs = {}) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = String(text);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    return node;
  };
  root.replaceChildren();
  const heading = el('h1', 'Prop firm account connections');
  const notice = el('p', 'Six firm panels with read-only account verification. Orders and asset eligibility remain blocked until firm rules and per-contract margin are verified. ICARUS will not invent 5x, 10x, 25x or 50x futures leverage presets: the account snapshot does not provide permitted contracts or their margin schedule.');
  const status = el('p', 'Loading prop firm catalog…', {role: 'status', 'aria-live': 'polite'});
  const verified = el('section', null, {'aria-label': 'Verified firm status'});
  const rulePanel = el('section', null, {'aria-label': 'Firm rule coverage'});
  const mffuPanel = el('section', null, {'aria-label': 'My Funded Futures NinjaTrader connection'});
  const list = el('section', null, {'aria-label': 'Account connections'});
  const form = el('form');
  form.append(el('h2', 'Connect a prop firm account'));
  const fields = {};
  const input = (name, title, type = 'text', value = '') => {
    const label = el('label', title);
    const field = el('input', null, {name, type, autocomplete: 'off', maxlength: '4096'});
    field.value = value;
    fields[name] = field;
    label.append(field); form.append(label); return field;
  };
  const select = (name, title) => {
    const label = el('label', title), field = el('select', null, {name});
    fields[name] = field; label.append(field); form.append(label); return field;
  };
  input('id', 'Unique connection ID', 'text', 'prop_apex').pattern = '[A-Za-z0-9][A-Za-z0-9_-]{0,63}';
  input('alias', 'Display name', 'text', 'Prop firm account');
  const firm = select('firm_id', 'Prop firm');
  const program = select('program', 'Exact program / account type');
  const stage = select('stage', 'Account stage');
  const size = select('size', 'Documented account size');
  const variant = select('variant', 'Documented risk variant');
  const environment = input('environment', 'Connector environment', 'text', 'evaluation');
  environment.readOnly = true;
  input('account_id', 'Tradovate account ID (hashed before local save)', 'password');
  input('tv_username', 'Tradovate username');
  input('tv_password', 'Tradovate password', 'password');
  input('tv_app_id', 'Tradovate application ID');
  input('tv_app_version', 'Tradovate application version');
  input('tv_cid', 'Tradovate customer ID (CID)', 'password');
  input('tv_sec', 'Tradovate API secret (SEC)', 'password');
  input('tv_device_id', 'Tradovate device ID', 'text', globalThis.crypto?.randomUUID?.() || 'icarus-device');
  input('owner_token', 'Local ICARUS owner/admin token', 'password');
  fields.owner_token.closest('label').append(el('small','Not an MFFU or NinjaTrader login; use the token configured when this local ICARUS server starts.'));
  const secretNotice = el('p', 'Credentials are submitted only to the local ICARUS service and require its encrypted credential store. They are never sent to chat or echoed back.');
  const mffuAccountName = el('input', null, {name:'mffu_account_name', type:'text', autocomplete:'off', maxlength:'128'});
  const mffuAccountLabel = el('label','Exact NinjaTrader account name');
  mffuAccountLabel.append(mffuAccountName);
  const mffuOwner = el('input', null, {type:'checkbox', name:'mffu_owner_attested'});
  const mffuOwnerLabel = el('label', 'I am the MFFU account owner, will use my own device, and have connected the MFFU-provided credentials inside NinjaTrader.');
  mffuOwnerLabel.prepend(mffuOwner);
  const mffuPair = el('button', 'Create one-time NinjaTrader pairing code', {type:'button', disabled:'disabled'});
  const mffuPairCode = el('p', 'No MFFU bridge paired.', {role:'status','aria-live':'polite'});
  const mffuStatus = el('section', 'Refresh account status to load current MFFU rule preview and connection gates.', {'aria-label':'MFFU connection and rule status',role:'status','aria-live':'polite'});
  const mffuInstructions = el('p', 'MFFU login credentials are entered in NinjaTrader using the MFFU dashboard login. In NinjaTrader Desktop, configure My NinjaTrader and set Account Type to Simulation. ICARUS does not collect or store the MFFU password.');
  const mffuLoginGuide=el('a','Official MFFU NinjaTrader login instructions',{href:'https://help.myfundedfutures.com/en/articles/10082979-ninjatrader-login-instructions',target:'_blank',rel:'noopener noreferrer'});
  mffuInstructions.append(' ',mffuLoginGuide);
  const mffuSetup=el('details');
  mffuSetup.append(el('summary','Owner setup for NinjaTrader Desktop'));
  const mffuSteps=el('ol');
  mffuSteps.append(
    el('li','On the account owner’s own Windows computer, sign in to NinjaTrader Desktop with MFFU-issued credentials. Select the MFFU My NinjaTrader connection and Simulation account type.'),
    el('li','Save all six files below together with their original names. Verify the downloads against the release manifest. For an SDK inventory before installation, run Test-IcarusMffuPrerequisites.ps1 without hash arguments. Build both C# files together using the project file.'),
    el('li','Start ICARUS on the same computer. Select the exact MFFU program, stage, size and variant, enter the NinjaTrader account name, attest ownership and create a one-time code.'),
    el('li','For source staging, choose Copy PowerShell installer command and run it from that folder. After staging, follow README.md to check both installed source hashes and verify compilation and loading separately. CONNECTED_SIMULATED shows telemetry only. Account qualification and orders remain blocked.')
  );
  const mffuDownloads=el('p');
  const sourceBase='https://raw.githubusercontent.com/reppiks490/Icarus/74bdfc093027b46fc261058416ee063c7dd0bebb/integration/mffu-ninjatrader/';
  for(const [label,path] of [
    ['Download ICARUS MFFU NinjaTrader AddOn','IcarusMffuBridge.cs'],
    ['Download ICARUS MFFU lifecycle spool','MffuLifecycleSpool.cs'],
    ['Download ICARUS MFFU build project','IcarusMffuBridge.csproj'],
    ['Download ICARUS MFFU pairing installer','Install-IcarusMffuBridge.ps1'],
    ['Download NinjaTrader SDK preflight','Test-IcarusMffuPrerequisites.ps1'],
    ['View complete owner setup instructions','README.md']
  ]) {
    const link=el('a',label,{href:sourceBase+path,target:'_blank',rel:'noopener noreferrer'});
    mffuDownloads.append(link,el('br'));
  }
  mffuSetup.append(mffuSteps,mffuDownloads);
  mffuPanel.append(el('h2','My Funded Futures / NinjaTrader Desktop'),mffuInstructions,mffuSetup,mffuAccountLabel,mffuOwnerLabel,mffuPair,mffuPairCode,mffuStatus);
  const submit = el('button', 'Save secure account configuration', {type: 'submit'});
  const refresh = el('button', 'Refresh account inventory', {type: 'button'});
  form.append(secretNotice, submit);
  root.append(heading, notice, status, verified, mffuPanel, list, rulePanel, form, refresh);
  submit.disabled = true;
  for(const name of ['account_id','tv_username','tv_password','tv_app_id','tv_app_version','tv_cid','tv_sec','tv_device_id']) fields[name].disabled = true;
  let firms = [], busy = false, secureStore = false, mffuPairIssued = false, mffuPairChanged = false, mffuPairExpired = false, mffuPairExpiryTimer = null;
  function clearMffuPairExpiry() {
    if(mffuPairExpiryTimer!==null) { clearTimeout(mffuPairExpiryTimer); mffuPairExpiryTimer=null; }
  }

  async function request(path, options = {}) {
    const response = await fetch(path, {credentials:'same-origin', cache:'no-store', ...options});
    if (!response.ok) {
      let detail = 'Account request unavailable ('+response.status+').';
      try { const body=await response.json(); detail=body.detail||body.error||detail; } catch {}
      throw new Error(detail);
    }
    return response.json();
  }
  function auth() {
    if (!fields.owner_token.value) throw new Error('Enter the ICARUS owner token.');
    return {'Content-Type':'application/json', 'Authorization':'Bearer '+fields.owner_token.value};
  }
  function selectedProgram() {
    const selected=firms.find(x=>x.id===firm.value);
    return program.value===''?undefined:selected?.account_types?.[Number(program.value)];
  }
  function updatePrograms() {
    const selected=firms.find(x=>x.id===firm.value), prior=program.value;
    program.replaceChildren();
    if(selected?.id==='myfundedfutures') program.append(el('option','Select exact MFFU program / account agreement',{value:''}));
    for (const [i,p] of (selected?.account_types||[]).entries()) program.append(el('option',p.name,{value:String(i)}));
    if(selected?.id==='myfundedfutures') program.value='';
    else if (prior && Number(prior)<program.options.length) program.value=prior;
    updateStages();
    fields.firm_id.value=selected?.id||'';
    fields.id.value='prop_'+(selected?.id||'firm');
    fields.alias.value=(selected?.name||'Prop firm')+' account';
  }
  function updateVariants() {
    const p=selectedProgram(), selected=firms.find(x=>x.id===firm.value);
    let variants=p?.variants||[];
    if(selected?.id==='myfundedfutures') {
      if(!size.value) variants=[];
      else if(p?.name==='Builder'&&Number(size.value)!==50000) {
        variants=variants.filter(v=>!String(v).startsWith('Alternate MLL add-on:'));
      }
    }
    variant.replaceChildren(el('option','Exact risk variant not assigned',{value:''}));
    for(const [i,v] of (p?.variants||[]).entries()) {
      if(variants.includes(v)) variant.append(el('option',v,{value:String(i)}));
    }
  }
  function updateStages() {
    const p=selectedProgram();
    stage.replaceChildren();
    const supportedStages=['Evaluation','Sim Funded','Legacy Evaluation','Legacy Sim Funded'];
    const configuredStages=p?.integration_route==='NINJATRADER_DESKTOP_SIMULATION'?(p.stages||[]).filter(s=>supportedStages.includes(s)):(p?.stages||[]);
    const stages=firm.value==='myfundedfutures'&&p?.name==='Pro 50K One Day'
      ? configuredStages.filter(s=>s==='Evaluation') : configuredStages;
    for (const s of stages) stage.append(el('option',s,{value:s}));
    size.replaceChildren(el('option','Size / exact agreement not assigned',{value:''}));
    const sizes=[...(p?.documented_sizes_usd||[]),...(p?.funded_progression_sizes_usd||[])];
    for(const n of [...new Set(sizes)].sort((a,b)=>Number(a)-Number(b))) size.append(el('option','USD '+Number(n).toLocaleString('en-US'),{value:String(n)}));
    updateVariants();
    updateEnvironment();
    updateRoute();
  }
  function updateRoute() {
    const isMffu=firm.value==='myfundedfutures';
    for(const name of ['account_id','tv_username','tv_password','tv_app_id','tv_app_version','tv_cid','tv_sec','tv_device_id']) {
      fields[name].closest('label').hidden=isMffu;
      fields[name].disabled=isMffu||!secureStore;
    }
    const p=selectedProgram();
    const ntRoute=p?.integration_route==='NINJATRADER_DESKTOP_SIMULATION';
    mffuPanel.hidden=!isMffu;
    mffuPair.disabled=!isMffu||!ntRoute;
    submit.disabled=isMffu||!secureStore;
    if(!mffuPairIssued) {
      if(isMffu&&mffuPairChanged) mffuPairCode.textContent='Previous code is hidden but remains valid until it expires or is used once. Verify the current account details before creating another code.';
      else if(isMffu&&mffuPairExpired) mffuPairCode.textContent='Pairing code expired. Create a new one.';
      else if(isMffu&&!p) mffuPairCode.textContent='Select the exact MFFU program and account agreement before pairing.';
      else if(isMffu&&!ntRoute) mffuPairCode.textContent='This MFFU plan uses Hyperprop; the NinjaTrader route is unavailable for it.';
      else if(isMffu&&ntRoute) mffuPairCode.textContent='Use MFFU-issued credentials in NinjaTrader Desktop, then pair this local account.';
      else mffuPairCode.textContent='No MFFU bridge paired.';
    }
  }
  function updateEnvironment() {
    const value=stage.value.toLowerCase();
    environment.value=value.includes('live')&&!value.includes('sim')?'funded':value.includes('eval')||value==='qualification'?'evaluation':'simulated';
  }
  function invalidateMffuPair() {
    if(!mffuPairIssued) return;
    mffuPairIssued=false;
    mffuPairChanged=true;
    updateRoute();
  }
  for(const field of [firm,program,stage,size,variant,mffuAccountName]) {
    field.addEventListener(field===mffuAccountName?'input':'change', invalidateMffuPair);
  }
  firm.addEventListener('change', updatePrograms);
  program.addEventListener('change', updateStages);
  size.addEventListener('change', () => { if(firm.value==='myfundedfutures') updateVariants(); });
  stage.addEventListener('change', () => { updateEnvironment(); updateRoute(); });

  async function loadCatalog() {
    try {
      const data=await request('/api/prop-firm-catalog');
      const ids=new Set(['apex','lucid','myfundedfutures','goat','tradeify','takeprofittrader']);
      firms=(data.firms||[]).filter(x=>ids.has(x.id));
      firms.sort((a,b)=>Number(b.id==='myfundedfutures')-Number(a.id==='myfundedfutures'));
      firm.replaceChildren();
      for(const x of firms) firm.append(el('option',x.name,{value:x.id}));
      updatePrograms();
      status.textContent=firms.length===6?'Six firm panels loaded.':'Firm catalog incomplete; account configuration disabled.';
      updateRoute();
      list.replaceChildren(el('h2','Configured accounts'),el('p','Enter the ICARUS owner token and use Refresh account status to load secure account inventory.'));
    } catch(e) { status.textContent='Prop firm catalog unavailable: '+e.message; submit.disabled=true; }
  }
  async function loadAccounts() {
    const data=await request('/api/account-connections', {headers: auth()});
    secureStore=data.credential_entry?.encrypted_local_store_available===true;
    updateRoute();
    secretNotice.textContent=firm.value==='myfundedfutures'
      ? 'MFFU credentials are entered directly in NinjaTrader using the MFFU dashboard login. ICARUS never collects or stores them.'
      : secureStore
        ? 'Encrypted local credential storage is available. Tradovate API entitlement is account dependent. The adapter reads account and margin snapshots only.'
        : 'Credential entry is unavailable: the ICARUS encrypted local store has no provisioned master key. Configure that key before entering credentials.';
    list.replaceChildren(el('h2','Configured accounts'));
    verified.replaceChildren(el('h2','Verified dashboard connection'));
    const current=Array.isArray(data.dashboard_status)?data.dashboard_status:[];
    if(current.length) for(const c of current) verified.append(el('p',c.firm+' · '+c.program+' · '+c.status+' · read-only'));
    else verified.append(el('p','No fresh verified prop firm connection. The main dashboard should show no firm as connected.'));
    if(!(data.connections||[]).length) list.append(el('p','No account connections configured.'));
    rulePanel.replaceChildren(el('h2','Firm rule and trading scope'));
    const firmNames=new Set(firms.map(x=>x.name.toLowerCase()));
    const policies=(data.rules||[]).filter(x=>firmNames.has(String(x.firm||'').toLowerCase()));
    for(const policy of policies) {
      const card=el('details');
      card.append(el('summary',policy.firm+' / '+policy.program+'  -  '+policy.status),
        el('p',policy.explanation||'Rule scope is not yet verified.'));
      const blockers=el('ul');
      for(const clause of [...(policy.unknown_clauses||[]),...(policy.unsupported_clauses||[])]) blockers.append(el('li',clause));
      card.append(blockers);
      const confirmedClauses=policy.confirmed_source_clauses||[];
      if(confirmedClauses.length) {
        card.append(el('p','Confirmed from current firm sources:'));
        const confirmed=el('ul');
        for(const clause of confirmedClauses) confirmed.append(el('li',clause));
        card.append(confirmed);
      }
      rulePanel.append(card);
    }
    if(!policies.length) rulePanel.append(el('p','No verified rule record matches the selected six firms. New intents stay blocked.'));
    for(const row of data.connections||[]) {
      const card=el('article');
      card.append(el('h3',row.alias||row.id),el('p',row.firm+' · '+row.program+' · '+row.environment),el('p',row.status+' · rules '+(row.policy_status||'UNVERIFIED')+' · orders disarmed'));
      if(row.readback && row.platform==='tradovate_readonly') card.append(el('p',
        'Net liquidation '+(row.readback.net_liquidation??'unreported')+
        ' · initial margin '+(row.readback.initial_margin??'unreported')+
        ' · maintenance margin '+(row.readback.maintenance_margin??'unreported')+
        ' · open P&L '+(row.readback.open_pnl??'unreported')+
        '. Account margin readback does not establish per-contract eligibility.'));
      const connect=el('button','Verify account readback',{type:'button'});
      connect.addEventListener('click',async()=>{
        if(busy)return; busy=true;connect.disabled=true;
        try { const result=await request('/admin/account-connections/'+encodeURIComponent(row.id)+'/connect',{method:'POST',headers:auth(),body:'{}'});status.textContent=row.firm+': '+result.status;await loadAccounts(); }
        catch(e){status.textContent=e.message;}
        finally{busy=false;connect.disabled=false;fields.owner_token.value='';}
      });
      card.append(connect);list.append(card);
    }
  }
  form.addEventListener('submit',async event=>{
    event.preventDefault();if(busy)return;
    if(!secureStore){status.textContent='Encrypted credential storage is not provisioned; no credentials were submitted.';return;}
    busy=true;submit.disabled=true;
    try {
      if(firms.length!==6)throw new Error('All six firm panels must be available.');
      if(!/^[1-9][0-9]*$/.test(fields.account_id.value)||!globalThis.crypto?.subtle)throw new Error('Enter the exact account ID in a secure browser context.');
      const selectorInput='tradovate_readonly:'+firm.value+':'+fields.account_id.value;
      const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(selectorInput));
      const account_selector=Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('');
      const required=['tv_username','tv_password','tv_app_id','tv_app_version','tv_cid','tv_sec','tv_device_id'];
      if(required.some(name=>!fields[name].value))throw new Error('Complete all Tradovate credential fields.');
      const p=selectedProgram();
      const body={id:fields.id.value,alias:fields.alias.value,platform:'tradovate_readonly',environment:environment.value,
        firm:firms.find(x=>x.id===firm.value).name,program:[p?.name,stage.value,fields.size.value?('USD '+fields.size.value):'',fields.variant.value?('risk variant '+fields.variant.value):''].filter(Boolean).join(' / '),account_selector,
        credential_refs:{},credentials:{username:fields.tv_username.value,password:fields.tv_password.value,
          app_id:fields.tv_app_id.value,app_version:fields.tv_app_version.value,cid:fields.tv_cid.value,
          sec:fields.tv_sec.value,device_id:fields.tv_device_id.value}};
      const result=await request('/admin/account-connections',{method:'POST',headers:auth(),body:JSON.stringify(body)});
      status.textContent='Saved '+result.id+' as '+result.status+'. Run Verify account readback to confirm access.';
      await loadAccounts();
    } catch(e) { status.textContent=e.message; }
    finally {
      for(const name of ['tv_username','tv_password','tv_app_id','tv_app_version','tv_cid','tv_sec','account_id','owner_token']) fields[name].value='';
      busy=false;updateRoute();
    }
  });
  mffuPair.addEventListener('click',async()=>{
    if(busy)return;
    const host=globalThis.location?.hostname?.toLowerCase();
    if(globalThis.location?.protocol!=='http:'||!['localhost','127.0.0.1'].includes(host)) {
      mffuPairCode.textContent='Open the MFFU-enabled ICARUS connections panel on the account owner’s local HTTP loopback server; hosted, HTTPS, or non-loopback dashboards cannot pair with the NinjaTrader AddOn.';
      return;
    }
    const selected=firms.find(x=>x.id===firm.value), p=selectedProgram();
    if(!selected||selected.id!=='myfundedfutures') {mffuPairCode.textContent='Select My Funded Futures in the prop firm selector first.';return;}
    if(!mffuOwner.checked) {mffuPairCode.textContent='The account owner must attest before pairing.';return;}
    if(!p||p.integration_route!=='NINJATRADER_DESKTOP_SIMULATION') {mffuPairCode.textContent='This MFFU program has no verified NinjaTrader route. Signature accounts require Hyperprop.';return;}
    if(!mffuAccountName.value.trim()) {mffuPairCode.textContent='Enter the exact account name displayed in NinjaTrader before pairing.';return;}
    if(!stage.value||!fields.size.value) {mffuPairCode.textContent='Select the exact MFFU program, stage, and account size first.';return;}
    const selectedVariant=p?.variants?.length
      ? (fields.variant.value?p.variants[Number(fields.variant.value)]:null)
      : 'Default / no add-on';
    if(p?.variants?.length&&!selectedVariant) {
      mffuPairCode.textContent='Choose the exact MFFU risk/add-on variant from the account agreement before pairing.';
      return;
    }
    if(!fields.owner_token.value) {mffuPairCode.textContent='Enter the ICARUS owner token to create the local pair.';return;}
    busy=true;mffuPair.disabled=true;
    try {
      const result=await request('/admin/mffu-bridge/pair',{method:'POST',headers:auth(),body:JSON.stringify({
        connection_id:'mffu_'+(globalThis.crypto?.randomUUID?.()||('pair_'+Date.now())),
        program:p.name,stage:stage.value,size_usd:Number(fields.size.value),
        variant:selectedVariant,
        account_name:mffuAccountName.value.trim(),owner_attested:true
      })});
      clearMffuPairExpiry();
      mffuPairIssued=true;
      mffuPairChanged=false;
      mffuPairExpired=false;
      mffuPairCode.replaceChildren(el('strong','One-time pairing code: '),el('code',result.pairing_code),
        el('span',' · expires in '+result.expires_in_seconds+' seconds. Enter this on the account owner’s NinjaTrader desktop using the ICARUS MFFU bridge AddOn.'));
      const copyCommand=el('button','Copy PowerShell installer command',{type:'button'});
      copyCommand.addEventListener('click',async()=>{
        const accountName=mffuAccountName.value.trim().replace(/'/g,"''");
        const command=".\\Install-IcarusMffuBridge.ps1 -ServerUrl '"+globalThis.location.origin+"' -PairingCode '"+result.pairing_code+"' -AccountName '"+accountName+"'";
        try {
          if(!globalThis.navigator.clipboard?.writeText) throw new Error('clipboard unavailable');
          await globalThis.navigator.clipboard.writeText(command);
          status.textContent='PowerShell installer command copied. Run it from the folder containing the downloaded ICARUS files.';
        } catch(e) { status.textContent='Clipboard unavailable. Copy the installer command manually from the pairing code and account details.'; }
      });
      mffuPairCode.append(copyCommand);
      const ttlSeconds=Math.min(300,Math.max(1,Number(result.expires_in_seconds)||300));
      mffuPairExpiryTimer=setTimeout(()=>{
        mffuPairIssued=false;
        mffuPairChanged=false;
        mffuPairExpired=true;
        mffuPairExpiryTimer=null;
        mffuPairCode.textContent='Pairing code expired. Create a new one.';
      },ttlSeconds*1000);
      status.textContent='Pairing code created. Platform telemetry is not connected until the NinjaTrader AddOn completes pairing.';
    } catch(e) {mffuPairCode.textContent=e.message;}
    finally {busy=false;fields.owner_token.value='';updateRoute();}
  });
  let mffuReadbackGeneration=0;
  let mffuReadbackTimer=null;
  function clearMffuReadback(message) {
    if(mffuReadbackTimer!==null) {
      clearTimeout(mffuReadbackTimer);
      mffuReadbackTimer=null;
    }
    mffuStatus.replaceChildren(el('strong',message),
      el('p','Refresh with the local owner token to retrieve a new read-only observation. Orders remain blocked.'));
  }
  function invalidateMffuReadback(message) {
    ++mffuReadbackGeneration;
    clearMffuReadback(message);
  }
  fields.owner_token.addEventListener('input',()=>invalidateMffuReadback('Account status unavailable · DISARMED'));
  document.addEventListener('visibilitychange',()=>{
    if(document.hidden) invalidateMffuReadback('Observation expired · DISARMED');
  });
  refresh.addEventListener('click',async()=>{
    const generation=++mffuReadbackGeneration;
    clearMffuReadback('Refreshing account status · DISARMED');
    try {
      const headers=auth();
      await loadAccounts();
      if(generation!==mffuReadbackGeneration) return;
      const started=performance.now();
      const bridge=await request('/api/mffu-bridge',{headers});
      if(generation!==mffuReadbackGeneration) return;
      const connected=bridge.connection_status==='CONNECTED_SIMULATED';
      const age=bridge.freshness_seconds;
      const remaining=Number.isFinite(age)&&age>=0&&age<=5
        ? 5000-age*1000-(performance.now()-started) : 0;
      if(connected && remaining<=0) {
        clearMffuReadback('Observation expired · DISARMED');
        return;
      }
      const limits=bridge.public_rule_preview?.limits;
      const rows=[];
      if(limits) {
        rows.push('Public limits preview only; inactive and not an account qualification.');
        rows.push('Plan: '+limits.program+' · '+limits.stage+' · USD '+Number(limits.size_usd).toLocaleString('en-US')+(limits.variant?' · '+limits.variant:''));
        const dailyLossText=limits.daily_loss_rule_status==='CONFLICTED'
          ? 'conflicting official MFFU sources; threshold not verified'
          : limits.daily_loss_usd==null||limits.daily_loss_usd===0
            ? 'none published'
            : '$'+limits.daily_loss_usd+' '+limits.daily_loss_behavior;
        rows.push('Maximum loss: $'+limits.max_loss_usd+' ('+limits.drawdown_type+'). Daily loss: '+dailyLossText+'.');
        for(const conflict of (limits.rule_conflicts||[])) {
          if(conflict.status==='CONFLICTED') rows.push('Rule conflict: '+conflict.rule+' · conflicting official MFFU sources; exact agreement or firm clarification is required.');
        }
        rows.push('Position caps: '+limits.max_minis+' minis / '+limits.max_micros+' micros; combined '+limits.max_combined_mini_equivalent+' mini-equivalent; MBT counts as a mini.');
        rows.push('Tier 1 news: '+(limits.tier1_news_allowed?'allowed for this stage':'prohibited for this stage')+'; all news requires flat positions and orders 2 minutes before and after.');
        rows.push('News enforcement: no live MFFU release calendar or auto-flatten route is active; proposal preflight blocks until these controls are verified.');
        rows.push('Published futures list (public preview): '+limits.publicly_tradeable_instruments.join(', ')+'.');
        rows.push('Currently restricted products: '+limits.restricted_instruments.join(', ')+'. Micro metals total cap: '+limits.micro_metal_total_cap+'.');
        rows.push('General trading window: '+limits.session_start+'–'+limits.session_end+' '+limits.session_timezone+'.');
        rows.push('Conduct: MFFU policy pages differ on copy trading; owner-only activity and no shared devices are explicit. Confirm any friend/account-copy arrangement with MFFU; collaborative identical/opposite strategies across unconnected accounts are listed as prohibited.');
        rows.push('Profit target: '+(limits.profit_target_usd==null?'not applicable to this stage':'$'+limits.profit_target_usd)+'; consistency: '+(limits.consistency_percent==null?'none published':limits.consistency_percent+'%')+'; minimum days: '+(limits.minimum_trading_days==null?'not specified':limits.minimum_trading_days)+'.');
      } else rows.push('No exact public plan preview; selected account remains blocked.');
      const usage=bridge.account_usage_verification;
      if(usage?.status==='PARTIAL_READBACK_ONLY') {
        const executionCount=usage.current_session_execution_count==null?'unreported':usage.current_session_execution_count;
        const executionScope=usage.execution_history_scope==='CURRENT_NINJATRADER_SESSION_ONLY'?'current NinjaTrader session only':'unavailable';
        rows.push('Account usage readback: '+usage.open_position_count+' open positions and '+usage.working_order_count+' working orders; '+executionCount+' current-session executions. Telemetry is partial and read-only; broker fills are not reconciled to the ICARUS strategy ledger.');
        rows.push('NinjaTrader connection mode: '+(usage.simulation_connection_mode_verified?'Simulation verified':'not verified')+'; execution history: '+executionScope+'.');
        const account=bridge.account||{};
        const money=value=>value==null?'unreported':(account.currency||'USD')+' '+Number(value).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
        rows.push('NinjaTrader account telemetry (read-only): cash '+money(account.cash)+'; net liquidation '+money(account.net_liquidation)+'; unrealized P&L '+money(account.unrealized_pnl)+'.');
        rows.push('NinjaTrader-reported realized P&L: '+money(account.realized_pnl)+' (gross '+money(account.gross_realized_pnl)+'); MFFU daily-P&L and session reset alignment are unverified.');
        rows.push('Margin telemetry (read-only): buying power '+money(account.buying_power)+'; initial '+money(account.initial_margin)+'; maintenance '+money(account.maintenance_margin)+'; intraday '+money(account.intraday_margin)+'; excess initial '+money(account.excess_initial_margin)+'. These are not MFFU-qualified available margin or per-contract margin.');
        rows.push('Full account usage verification: NOT VERIFIED. Missing: '+usage.missing_for_full_verification.join(', ')+'.');
      } else {
        rows.push('Account usage verification: unavailable; no fresh NinjaTrader Simulation snapshot is connected.');
      }
      rows.push('Orders are blocked. Identity is not firm-verified; margin, exact agreement, asset eligibility and full account rules are not qualified.');
      const ruleList=el('ul');
      for(const row of rows) ruleList.append(el('li',row));
      mffuStatus.replaceChildren(el('strong',bridge.connection_status+' · '+(bridge.armed?'ARMED':'DISARMED')),ruleList);
      if(bridge.blockers?.length) {
        mffuStatus.append(el('p','Blocking gates: '+bridge.blockers.join(' · ')));
      }
      const proposal=bridge.last_strategy_intent;
      if(proposal) {
        mffuStatus.append(el('strong','Last strategy proposal · orders remain blocked'));
        const proposalBlockers=Array.isArray(proposal.preflight_blockers)?proposal.preflight_blockers:[];
        if(proposalBlockers.length) {
          const proposalList=el('ul');
          for(const reason of proposalBlockers) proposalList.append(el('li',reason));
          mffuStatus.append(proposalList);
        }
      }
      const comparison=bridge.readback_comparison;
      if(bridge.connection_status==='CONNECTED_SIMULATED' && comparison?.status==='PARTIAL_WINDOW_COMPARISON_ONLY') {
        const count=key=>Number.isSafeInteger(comparison[key])&&comparison[key]>=0?String(comparison[key]):'unavailable';
        mffuStatus.append(el('strong','Observed order/execution quantities · incomplete callback window'));
        mffuStatus.append(el('p','Quantity matches: '+count('observed_quantity_match_count')+'; mismatches: '+count('observed_quantity_mismatch_count')+'.'));
        mffuStatus.append(el('p','Unmatched executions: '+count('unmatched_execution_count')+'; orphan corrections: '+count('orphan_correction_count')+'; identity conflicts: '+count('identity_conflict_count')+'; missing identities: '+count('missing_identity_count')+'; duplicate execution adds: '+count('duplicate_execution_add_count')+'.'));
        mffuStatus.append(el('p','Complete history and strategy reconciliation are NOT VERIFIED. Quantity matches do not authorize orders.'));
      }
      const lifecycle=bridge.last_account_lifecycle_event;
      if(lifecycle) {
        const size=lifecycle.kind==='EXECUTION_UPDATE'
          ? String(lifecycle.execution_operation)+' · qty '+String(lifecycle.execution_quantity)
          : String(lifecycle.filled)+'/'+String(lifecycle.quantity)+' filled';
        const reference=lifecycle.execution_id||lifecycle.order_id||lifecycle.event_id;
        const details=[lifecycle.kind,lifecycle.instrument,reference,lifecycle.order_state,size,
          lifecycle.price==null?'':'@ '+lifecycle.price,lifecycle.observed_at_utc].filter(Boolean);
        mffuStatus.append(el('strong','Latest NinjaTrader order/execution readback · not reconciled'));
        mffuStatus.append(el('p',details.join(' · ')));
      }
      status.textContent=(connected?'Fresh read-only account observation loaded; ':'Account observation unavailable; ')+'MFFU orders remain blocked pending complete rule and execution verification.';
      if(connected) mffuReadbackTimer=setTimeout(()=>{
        if(generation===mffuReadbackGeneration) invalidateMffuReadback('Observation expired · DISARMED');
      },remaining);
    } catch(e){
      if(generation===mffuReadbackGeneration) {
        clearMffuReadback('Account status unavailable · DISARMED');
        status.textContent=e.message;
      }
    }
  });
  loadCatalog();
})();
