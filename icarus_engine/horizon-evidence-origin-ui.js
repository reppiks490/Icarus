/* ICARUS Horizon: read-only, source-qualified frozen research receipt observer.
 * The owner-authenticated server already verifies byte-pinned Blackbox releases.
 * This display checks server-qualified release ids and original ancestry.
 * A research fixture is never a verified link to paper portfolio observations.
 */
(function (root) {
  'use strict';
  const EMPTY = Object.freeze({status:'UNLINKED_OBSERVATION',linkage:'UNLINKED_OBSERVATION',
    execution_authorized:false,production_decision_authorized:false});
  const INVALID = Object.freeze({status:'UNAVAILABLE',linkage:'UNLINKED_OBSERVATION',
    execution_authorized:false,production_decision_authorized:false});
  // These exact receipt ids come from the reviewed, byte-pinned native releases.
  // The backend, not the browser, verifies the Python-canonical source bytes.
  const RELEASE_BUNDLE_SHA256 = '08c21b704788ea816f1f6523f7cc5bb5a12fd24bde55e6402ff9ba965ba92255';
  const HEX64 = /^[0-9a-f]{64}$/;
  const OBJECT = value => value !== null && typeof value === 'object' && !Array.isArray(value);

  function canonical(value, state={nodes:0}) {
    if (++state.nodes > 4096) throw new RangeError('research payload too complex');
    if (Array.isArray(value)) return value.map(entry => canonical(entry,state));
    if (OBJECT(value)) {
      const out = {};
      for (const key of Object.keys(value).sort()) {
        if (['__proto__','prototype','constructor'].includes(key)) throw new TypeError('unsafe key');
        out[key] = canonical(value[key],state);
      }
      return out;
    }
    if (value === null || typeof value === 'string' || typeof value === 'boolean' ||
        (typeof value === 'number' && Number.isFinite(value))) return value;
    throw new TypeError('invalid research JSON');
  }

  async function sha256Json(input, host) {
    if (typeof host?.TextEncoder !== 'function' || !host?.crypto?.subtle?.digest) throw new TypeError('WebCrypto required');
    const encoded = new host.TextEncoder().encode(JSON.stringify(canonical(input)));
    if (encoded.length > 65536) throw new RangeError('research payload too large');
    const digest = await host.crypto.subtle.digest('SHA-256',encoded);
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2,'0')).join('');
  }

  async function validateResearchSnapshot(snapshot, host=root) {
    try {
      if (!OBJECT(snapshot) || snapshot.status !== 'AVAILABLE' ||
          snapshot.authority !== 'READ_ONLY_RESEARCH_OBSERVABILITY' ||
          snapshot.research_active !== false || snapshot.execution_authorized !== false ||
          snapshot.production_decision_authorized !== false ||
          !OBJECT(snapshot.experiment) || !OBJECT(snapshot.horizon) ||
          snapshot.horizon.status !== 'AVAILABLE' ||
          snapshot.horizon.execution_authorized !== false ||
          snapshot.horizon.production_decision_authorized !== false) return {...INVALID};
      const experiment = snapshot.experiment, horizon = snapshot.horizon.receipt;
      if (!OBJECT(horizon) || experiment.schema !== 'icarus-blackbox-transfer-v1' ||
          horizon.schema !== 'icarus-blackbox-horizon-v1' ||
          experiment.evidence_grade !== 'SYNTHETIC_FIXTURE' ||
          horizon.evidence_grade !== 'SYNTHETIC_FIXTURE' ||
          experiment.execution_authorized !== false ||
          experiment.production_decision_authorized !== false ||
          horizon.research_active !== false || horizon.execution_authorized !== false ||
          horizon.production_decision_authorized !== false ||
          horizon.source_transfer?.parent_receipt_id !== experiment.receipt_id ||
          !Number.isSafeInteger(horizon.source_transfer.families) ||
          horizon.source_transfer.families < 1 || horizon.source_transfer.families > 128 ||
          !OBJECT(horizon.paired) || horizon.paired.status !== 'AMBIGUOUS' ||
          horizon.paired.lower !== '-1/4' || horizon.paired.upper !== '1/4' ||
          horizon.source_transfer.families !== 5 || horizon.source_transfer.nominal_cases !== 12 ||
          experiment.threshold !== 3 || experiment.score_decimal_places !== 12 ||
          horizon.application_status !== 'CANDIDATE_CALLABLES_NOT_NATIVE_CONSUMERS' ||
          !HEX64.test(experiment.receipt_id || '') || !HEX64.test(horizon.receipt_id || '')) return {...INVALID};
      // JSON.parse loses Python's float-vs-int distinction (e.g., 3.0 -> 3).
      // Do not attempt a browser hash of the parsed whole receipt. The authenticated
      // backend has already checked the original raw release SHA and receipt ids.
      // This fixed pair pin is an additional presentation gate, not a signer.
      const size = receipt => new host.TextEncoder().encode(JSON.stringify(canonical(receipt))).length;
      if (size(experiment) > 65536 || size(horizon) > 65536 ||
          await sha256Json({experiment:experiment.receipt_id,horizon:horizon.receipt_id},host) !==
            RELEASE_BUNDLE_SHA256) return {...INVALID};
      return {status:'FROZEN_RECEIPT_VERIFIED',linkage:'UNLINKED_OBSERVATION',
        evidence_grade:'SYNTHETIC_FIXTURE',horizon_receipt_id:horizon.receipt_id,
        parent_receipt_id:experiment.receipt_id,paired_status:horizon.paired.status,
        lower:String(horizon.paired.lower || ''),upper:String(horizon.paired.upper || ''),
        families:horizon.source_transfer.families,
        execution_authorized:false,production_decision_authorized:false};
    } catch (_) { return {...INVALID}; }
  }

  function makeController({load,cryptoHost=root,onChange=()=>{}}={}) {
    if (typeof load !== 'function' || typeof onChange !== 'function') throw new TypeError('source loader required');
    let generation=0,closed=false,result={...EMPTY};
    function publish(value) { result=value; if (!closed) onChange({...result}); return {...result}; }
    const revoke=()=>{++generation;return publish({...EMPTY});};
    return Object.freeze({
      async verify(selection) {
        if (closed) return {...INVALID};
        const mine=++generation;
        publish({...EMPTY});
        if (!OBJECT(selection) || !/^(main|cc[1-4])$/.test(selection.workspace || '') ||
          typeof selection.epoch !== 'string' || !selection.epoch ||
          typeof selection.revision !== 'string' || !selection.revision ||
          !Number.isSafeInteger(selection.cursor) || selection.cursor < 0) return {...EMPTY};
        let receipt;
        try { receipt=await load('/api/blackbox-research'); }
        catch (_) { if (closed || mine !== generation) return {status:'STALE_REQUEST'};return publish({...INVALID}); }
        if (closed || mine !== generation) return {status:'STALE_REQUEST'};
        const checked=await validateResearchSnapshot(receipt,cryptoHost);
        if (closed || mine !== generation) return {status:'STALE_REQUEST'};
        return publish(checked);
      },
      invalidate:revoke,
      reset:revoke,
      close() { if (!closed) { revoke(); closed=true; } },
      state:()=>({...result}),
    });
  }

  function install(host=root) {
    const previous=host?.IcarusExperience, horizon=host?.IcarusHorizon, doc=host?.document;
    if (!previous || !horizon || typeof horizon.getState !== 'function' || !doc?.createElement ||
        typeof previous.update !== 'function') return false;
    if (host.IcarusHorizonEvidenceOriginInstalled) return true;
    let element=null, status=null, detail=null, button=null, identity=null;
    const add=(parent, tag, text, className) => {
      const item=doc.createElement(tag); if (className) item.className=className;
      item.textContent=text; parent.append(item); return item;
    };
    const controller=makeController({
      load: async path => {
        if (!host.IcarusClient || typeof host.IcarusClient.shared !== 'function') throw new TypeError('authenticated workspace client unavailable');
        return host.IcarusClient.shared(path);
      },
      cryptoHost:host,
      onChange:result=>render(result),
    });
    function render(result) {
      if (!element || !status || !detail) return;
      status.setAttribute('data-status',result.status);
      if (result.status==='FROZEN_RECEIPT_VERIFIED') {
        status.textContent='Verified frozen research receipt · Synthetic fixture';
        detail.textContent='Horizon '+result.horizon_receipt_id.slice(0,12)+' · source '+
          result.parent_receipt_id.slice(0,12)+' · '+result.families+' structural families · '+
          result.paired_status+' ['+result.lower+', '+result.upper+']. Unlinked to observation.';
      } else if (result.status==='UNAVAILABLE') {
        status.textContent='Research source unavailable or unverified';
        detail.textContent='No historical decision evidence is attached to this observation. An authenticated owner and a qualified frozen receipt are required.';
      } else {
        status.textContent='Unlinked to observation';
        detail.textContent='Check the frozen Blackbox research receipt without inventing a portfolio-to-decision link.';
      }
    }
    function ensure() {
      const parent=doc.querySelector('#hzObservationPanel');
      if (!parent) { element=null; return false; }
      if (element?.parentElement===parent) return true;
      element=doc.createElement('section'); element.className='hz-origin';
      element.setAttribute('aria-label','Horizon research evidence origin');
      add(element,'span','RESEARCH / PROVENANCE','hz-origin-eyebrow');
      add(element,'h3','Verify the origin.','hz-origin-title');
      status=add(element,'p','Unlinked to observation','hz-origin-status');
      status.setAttribute('role','status'); status.setAttribute('aria-live','polite');
      detail=add(element,'p','Check the frozen Blackbox research receipt without inventing a portfolio-to-decision link.','hz-origin-detail');
      button=add(element,'button','Verify frozen source','hz-origin-button');
      button.type='button';
      button.addEventListener('click',()=>{
        const selected=horizon.getState();
        const context=normalizeIdentity(selected);
        if (!context) {controller.invalidate();return;}
        button.disabled=true;
        return controller.verify(context).finally(()=>{ if (button?.isConnected !== false) button.disabled=false; });
      });
      parent.appendChild(element);
      render(controller.state());
      return true;
    }
    function normalizeIdentity(selected) {
      if (!selected || !/^(main|cc[1-4])$/.test(selected.workspace||'') ||
          typeof selected.epoch !== 'string' || !selected.epoch ||
          !Number.isSafeInteger(selected.selectedTs) || selected.selectedTs < 0 ||
          selected.revision === null || selected.revision === undefined) return null;
      return {workspace:selected.workspace,epoch:selected.epoch,revision:String(selected.revision),cursor:selected.selectedTs};
    }
    function refresh() {
      const selected=normalizeIdentity(horizon.getState());
      const next=JSON.stringify(selected);
      if (next !== identity) {identity=next;controller.invalidate();}
      ensure();
    }
    const wrapper={...previous,
      update(...args) { const result=previous.update.apply(this,args); refresh();return result; },
    };
    if (typeof previous.init==='function') wrapper.init=function(...args){const result=previous.init.apply(this,args);refresh();return result;};
    if (typeof previous.chart==='function') wrapper.chart=function(...args){const result=previous.chart.apply(this,args);refresh();return result;};
    host.IcarusExperience=Object.freeze(wrapper);
    if (typeof doc.addEventListener==='function') {
      doc.addEventListener('icarus:horizon-selection',()=>refresh());
      // The native dashboard changes credentials through #saveTok without a reload.
      doc.addEventListener('click',event=>{ if (event.target?.closest?.('#saveTok')) controller.invalidate(); });
    }
    if (typeof host.addEventListener==='function') host.addEventListener('storage',event=>{
      if (!event || event.key === 'icarus-engine-token' || event.key === null) controller.invalidate();
    });
    if (typeof host.addEventListener==='function') host.addEventListener('pagehide',()=>controller.invalidate());
    host.IcarusHorizonEvidenceOriginInstalled=true;
    return true;
  }

  const api=Object.freeze({validateResearchSnapshot,makeController,install});
  root.IcarusHorizonEvidenceOrigin=api;
  if (typeof module!=='undefined' && module.exports) module.exports=api;
  if (typeof window!=='undefined' && window===root) install(root);
})(typeof window !== 'undefined' ? window : globalThis);
