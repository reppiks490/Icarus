(() => {
  'use strict';
  const el = id => document.getElementById(id);
  let generation = 0, controller;
  const text = (id, value) => { el(id).textContent = String(value ?? 'Unavailable'); };
  function clear() {
    for (const id of ['bb-genome','bb-expression','bb-invariants','bb-limitations','bb-rios','bb-oracle','bb-receipt','bb-geometry-name','bb-proposal','bb-falsifier','bb-rios-audit','bb-rios-audit-id','bb-science-status','bb-science-anchor','bb-science-conflict','bb-science-independence','bb-science-receipt']) text(id,'Unavailable');
    text('bb-grade','No evaluation receipt loaded.');
    el('bb-domains').replaceChildren(); el('bb-cases').replaceChildren(); el('bb-geometry').replaceChildren(); el('bb-science-paths').replaceChildren();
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
  window.addEventListener('storage',event=>{if(event.key==='icarus-engine-token')refresh();});
  refresh();
})();
