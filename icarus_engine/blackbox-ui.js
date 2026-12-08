(() => {
  'use strict';
  const el = id => document.getElementById(id);
  let generation = 0, controller;
  const text = (id, value) => { el(id).textContent = String(value ?? 'Unavailable'); };
  function clear() {
    window.IcarusBlackboxAtlas.reset();
    for (const id of ['bb-genome','bb-expression','bb-invariants','bb-limitations','bb-rios','bb-oracle','bb-receipt','bb-geometry-name','bb-proposal','bb-falsifier','bb-rios-audit','bb-rios-audit-id','bb-science-status','bb-science-anchor','bb-science-conflict','bb-science-independence','bb-science-receipt','bb-horizon-status','bb-horizon-paired','bb-horizon-regret','bb-horizon-veto','bb-horizon-calibration','bb-horizon-coverage','bb-horizon-applications','bb-horizon-receipt','bb-horizon-families','bb-horizon-advantage','bb-horizon-adoption','bb-horizon-family-members']) text(id,'Unavailable');
    text('bb-grade','No evaluation receipt loaded.');
    el('bb-domains').replaceChildren(); el('bb-cases').replaceChildren(); el('bb-geometry').replaceChildren(); el('bb-science-paths').replaceChildren(); el('bb-horizon-forecasts').replaceChildren();
  }
  function row(values) {
    const tr = document.createElement('tr');
    for (const value of values) { const td = document.createElement('td'); td.textContent = String(value); tr.append(td); }
    return tr;
  }
  const counts = x => [x.correct,x.incorrect,x.abstained].join(' / ');
  function render(data) {
    if (data.status !== 'AVAILABLE' || data.research_active !== false ||
        data.execution_authorized !== false || data.production_decision_authorized !== false ||
        data.experiment?.evidence_grade !== 'SYNTHETIC_FIXTURE' || data.rios?.runtime_integrated !== false ||
        !Array.isArray(data.genome) || !Array.isArray(data.experiment.domains)) throw new Error('unqualified evidence');
    const p = data.genome[0], r = data.rios, o = data.oracle, e = data.experiment;
    text('bb-genome',p.name); text('bb-expression',p.expression);
    text('bb-invariants','Invariants: '+p.invariants.join(', '));
    text('bb-limitations',p.limitations.join('; '));
    text('bb-rios',r.revision+' | '+r.reported_tests+' reported tests | runtime not integrated');
    text('bb-oracle',o.windows_scored+' / '+o.windows_frozen+' scored | '+o.original_method_gates_passed+' / '+o.original_method_gates_expected+' method gates');
    text('bb-grade','Synthetic fixture — fixed constructed stress cases; not independent market evidence.');
    for (const domain of e.domains) {
      el('bb-domains').append(row([domain.domain.replaceAll('_',' '),domain.cases,counts(domain.candidate),counts(domain.rival)]));
      const section=document.createElement('section'), heading=document.createElement('h3');
      heading.textContent=domain.domain.replaceAll('_',' '); section.append(heading);
      const list=document.createElement('ul');
      for(const item of domain.candidate.results){
        const li=document.createElement('li');li.textContent=item.case_id+': '+item.outcome+' | expected '+item.expected+' | score '+(item.score??'abstain');list.append(li);
      }
      section.append(list);el('bb-cases').append(section);
    }
    if (data.geometry?.evidence_grade !== 'SYNTHETIC_FIXTURE' ||
        data.next_proposal?.state !== 'REVIEW_REQUIRED' ||
        data.next_proposal?.execution_authorized !== false ||
        data.next_proposal?.parent_receipt_id !== e.receipt_id ||
        data.genome.length !== 2) throw new Error('invalid geometry or proposal receipt');
    text('bb-geometry-name',data.genome[1].name);
    for (const c of data.geometry.cases) {
      el('bb-geometry').append(row([c.id,c.result.status,c.result.admissible_spacings.join(', ')||'None']));
    }
    text('bb-proposal',data.next_proposal.state+' | '+data.next_proposal.target_domain.replaceAll('_',' '));
    text('bb-falsifier',data.next_proposal.falsifier);
    const audit=data.rios_audit;
    if(data.rios_audit_status==='AVAILABLE' && audit?.evidence_grade==='SYNTHETIC_RETROSPECTIVE_REPLAY'
        && audit.parent_receipt_id===e.receipt_id && audit.research_active===false && audit.execution_authorized===false
        && audit.production_decision_authorized===false && audit.result?.execution_authorized===false){
      text('bb-rios-audit',audit.result.verdict+' | '+audit.result.n+' synthetic cases | '+audit.criterion);
      text('bb-rios-audit-id',audit.audit_id);
    }else{text('bb-rios-audit','UNAVAILABLE - no qualified offline audit');}
    const science=data.science?.receipt;
    if(data.science?.status==='AVAILABLE' && science?.evidence_grade==='SYNTHETIC_FIXTURE' &&
        science.execution_authorized===false && science.production_decision_authorized===false &&
        science.research_active===false && science.independence?.independence_proven===false){
      text('bb-science-status','AVAILABLE - synthetic fixture; source-qualified contract replay, no live evidence');
      text('bb-science-anchor',science.anchors.asof.status+' | exact value '+science.anchors.asof.value);
      text('bb-science-conflict',science.anchors.conflict.status+' | abstained');
      text('bb-science-independence',science.independence.nominal_claims+' claims / '+science.independence.root_families+' root families / '+science.independence.disjoint_components+' overlap groups');
      for(const domain of science.path_domains){
        const r=domain.result;
        el('bb-science-paths').append(row([domain.domain.replaceAll('_',' '),r.lower??'Unknown',r.upper??'Unknown',r.observed_samples+' / '+r.expected_samples+' samples']));
      }
      text('bb-science-receipt',science.receipt_id);
    }else{text('bb-science-status','UNAVAILABLE - qualified scientific receipt missing');}
    const hz=data.horizon?.receipt;
    let qualifiedHorizon = null;
    if(data.horizon?.status==='AVAILABLE' && hz?.evidence_grade==='SYNTHETIC_FIXTURE' &&
        hz.research_active===false && hz.execution_authorized===false && hz.production_decision_authorized===false &&
        hz.paired?.statistical_independence_proven===false && hz.regret?.scenario_exhaustiveness_proven===false &&
        hz.calibration?.coverage_guaranteed===false && hz.unknown_regret?.selected===null &&
        hz.source_transfer?.parent_receipt_id===e.receipt_id && hz.source_transfer?.adoption_status==='RESEARCH_ONLY' &&
        hz.source_transfer?.independence_proven===false && hz.source_transfer?.execution_authorized===false &&
        hz.application_status==='CANDIDATE_CALLABLES_NOT_NATIVE_CONSUMERS'){
      qualifiedHorizon = hz;
      const pair=hz.paired, reg=hz.regret, cal=hz.calibration;
      text('bb-horizon-status','AVAILABLE - synthetic retrospective controls; no live decision authority');
      text('bb-horizon-paired',pair.status+' | '+pair.lower+' to '+pair.upper+' | '+pair.paired+' / '+pair.population+' complete pairs');
      text('bb-horizon-regret',reg.status+' | candidate '+(reg.selected??'None')+' | worst regrets '+Object.entries(reg.maximum_regrets).map(([k,v])=>k+': '+v).join(', '));
      text('bb-horizon-veto',hz.unknown_regret.status+' | no selection');
      text('bb-horizon-calibration',cal.scored+' scored / '+cal.issued+' issued | '+cal.misses+' misses | '+cal.pending+' pending | '+cal.abstained_issuance+' no interval');
      text('bb-horizon-coverage','All-issued coverage bounds: '+(cal.issued_coverage_bounds?.lower??'Unknown')+' to '+(cal.issued_coverage_bounds?.upper??'Unknown'));
      for(const f of cal.forecasts)el('bb-horizon-forecasts').append(row([f.id,f.calibration_count,f.radius??'Abstained',f.outcome_status]));
      text('bb-horizon-applications',hz.applications.map(x=>x.method+': '+x.subsystems.join(', ')).join(' | '));
      const tr=hz.source_transfer;
      text('bb-horizon-families',tr.nominal_cases+' nominal cases / '+tr.families+' structural families');
      text('bb-horizon-advantage','Operational advantage '+(tr.operational?.lower??'Unknown')+' | latent bounds '+(tr.latent?.lower??'Unknown')+' to '+(tr.latent?.upper??'Unknown'));
      text('bb-horizon-adoption',tr.adoption_status+' | no independent qualification');
      el('bb-horizon-family-members').replaceChildren();
      for(const g of tr.groups){
        const item=document.createElement('p');item.textContent=g.members.join(', ')+' | '+g.status;el('bb-horizon-family-members').append(item);
      }
      text('bb-horizon-receipt',hz.receipt_id);
    }else{text('bb-horizon-status','UNAVAILABLE - qualified Horizon receipt missing');}
    window.IcarusBlackboxAtlas.render(data, qualifiedHorizon);
    text('bb-receipt',e.receipt_id);text('bb-status','AVAILABLE — packaged release evidence; research inactive');
  }
  async function refresh() {
    const current=++generation;
    controller?.abort(); controller=new AbortController();
    const signal=controller.signal;
    clear();text('bb-status','Loading release evidence...');
    const token=localStorage.getItem('icarus-engine-token');
    if(!token){text('bb-status','UNAVAILABLE — sign in on the main dashboard first');return;}
    const timer=setTimeout(()=>controller?.signal===signal&&controller.abort(),8000);
    try{
      const response=await fetch('/api/blackbox-research',{method:'GET',headers:{Authorization:'Bearer '+token},cache:'no-store',signal});
      if(!response.ok)throw new Error('request denied');
      const data=await response.json();
      if(current!==generation)return;
      if(localStorage.getItem('icarus-engine-token')!==token)throw new Error('session changed');
      render(data);
    }catch(error){if(current===generation){clear();text('bb-status','UNAVAILABLE — evidence or owner access unavailable');}}
    finally{clearTimeout(timer);}
  }
  el('bb-refresh').addEventListener('click',refresh);
  window.addEventListener('storage',event=>{if(event.key===null || event.key==='icarus-engine-token')refresh();});
  window.addEventListener('pageshow', event => { if (event.persisted) refresh(); });
  refresh();
})();
