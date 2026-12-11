/* Horizon observation/read-only research-link display adapter.
 * Accept only an owner-authenticated backend verdict, never browser-minted
 * assertions. Matching digests are presentation checks, not proof of origin.
 */
(function (root) {
  'use strict';
  const obsFields = [
    'version', 'workspace', 'engine_epoch', 'configuration_sha256',
    'session_scope_sha256', 'cursor_ms', 'equity_observation_sha256',
  ];
  const verdictFields = [
    'status', 'observation_sha256', 'research_receipt_sha256', 'research_repo',
    'research_commit', 'decision_id', 'evidence_grade',
    'execution_authorized', 'production_decision_authorized',
  ];
  const hex64 = /^[0-9a-f]{64}$/;
  const hex40 = /^[0-9a-f]{40}$/;
  const opaque = /^[A-Za-z0-9_.:-]{1,80}$/;
  const identifier = /^[A-Za-z0-9_-]{1,64}$/;
  const workspaces = new Set(['Main', 'CC1', 'CC2', 'CC3', 'CC4']);
  const repos = new Set(['reppiks490/Icarus', 'reppiks490/Icarus-engine']);
  const grades = new Set(['SYNTHETIC_FIXTURE', 'SOURCE_QUALIFIED_HISTORICAL']);

  function exactKeys(obj, keys) {
    return obj !== null && typeof obj === 'object' && !Array.isArray(obj) &&
      Object.keys(obj).length === keys.length &&
      keys.every(key => Object.prototype.hasOwnProperty.call(obj, key));
  }

  function validObservation(o) {
    return exactKeys(o, obsFields) && o.version === 'icarus-observation-v1' &&
      workspaces.has(o.workspace) && typeof o.engine_epoch === 'string' &&
      opaque.test(o.engine_epoch) &&
      typeof o.configuration_sha256 === 'string' && hex64.test(o.configuration_sha256) &&
      typeof o.session_scope_sha256 === 'string' && hex64.test(o.session_scope_sha256) &&
      typeof o.equity_observation_sha256 === 'string' && hex64.test(o.equity_observation_sha256) &&
      Number.isSafeInteger(o.cursor_ms) && o.cursor_ms >= 0;
  }

  function validVerdict(v) {
    return exactKeys(v, verdictFields) && v.status === 'LINKED_RESEARCH_ONLY' &&
      typeof v.observation_sha256 === 'string' && hex64.test(v.observation_sha256) &&
      typeof v.research_receipt_sha256 === 'string' && hex64.test(v.research_receipt_sha256) &&
      repos.has(v.research_repo) && typeof v.research_commit === 'string' &&
      hex40.test(v.research_commit) && typeof v.decision_id === 'string' &&
      identifier.test(v.decision_id) && grades.has(v.evidence_grade) &&
      v.execution_authorized === false && v.production_decision_authorized === false;
  }

  const empty = status => ({status, execution_authorized: false, production_decision_authorized: false});

  async function fingerprintObservation(observation) {
    if (!validObservation(observation)) throw new TypeError('invalid observation');
    if (!root.crypto || !root.crypto.subtle || typeof root.crypto.subtle.digest !== 'function' ||
        typeof root.TextEncoder !== 'function') throw new Error('WebCrypto unavailable');
    const ordered = Object.fromEntries(Object.keys(observation).sort().map(k => [k, observation[k]]));
    const data = new root.TextEncoder().encode(JSON.stringify(ordered));
    if (data.length > 4096) throw new RangeError('observation exceeds bound');
    const bytes = new Uint8Array(await root.crypto.subtle.digest('SHA-256', data));
    return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  }

  async function projectEvidenceAdmission(observation, serverVerdict) {
    if (!validObservation(observation)) return empty('INVALID_OBSERVATION');
    if (!validVerdict(serverVerdict)) return empty('UNLINKED_OBSERVATION');
    let digest;
    try {
      digest = await fingerprintObservation(observation);
    } catch (_error) {
      return empty('UNLINKED_OBSERVATION');
    }
    if (serverVerdict.observation_sha256 !== digest) return empty('STALE_SERVER_VERDICT');
    return {
      status: 'LINKED_RESEARCH_ONLY', observation_sha256: digest,
      research_receipt_sha256: serverVerdict.research_receipt_sha256,
      research_repo: serverVerdict.research_repo,
      research_commit: serverVerdict.research_commit,
      decision_id: serverVerdict.decision_id,
      evidence_grade: serverVerdict.evidence_grade,
      execution_authorized: false, production_decision_authorized: false,
    };
  }

  /* Guard asynchronous owner-authenticated verdict requests against stale
   * workspace, session, engine, cursor and logout changes. The supplied loader
   * must itself authenticate and qualify every verdict; this is not a verifier.
   */
  function createEvidenceAdmissionSession(loadVerdict, onChange) {
    if (typeof loadVerdict !== 'function' || typeof onChange !== 'function') {
      throw new TypeError('backend verdict loader and display listener required');
    }
    let generation = 0;
    let closed = false;
    function sameObservation(actual, snapshot) {
      return validObservation(actual) && obsFields.every(key => actual[key] === snapshot[key]);
    }
    function publish(value) {
      if (!closed) onChange(value);
      return value;
    }
    return Object.freeze({
      async select(observation) {
        if (closed) return empty('SESSION_CLOSED');
        const mine = ++generation;
        publish(empty('UNLINKED_OBSERVATION'));
        if (!validObservation(observation)) return publish(empty('INVALID_OBSERVATION'));
        const snapshot = Object.freeze({...observation});
        let verdict;
        try {
          verdict = await loadVerdict(snapshot);
        } catch (_error) {
          if (closed || mine !== generation) return empty('STALE_REQUEST');
          return publish(empty('UNLINKED_OBSERVATION'));
        }
        if (closed || mine !== generation || !sameObservation(observation, snapshot)) return empty('STALE_REQUEST');
        const projection = await projectEvidenceAdmission(snapshot, verdict);
        if (closed || mine !== generation || !sameObservation(observation, snapshot)) return empty('STALE_REQUEST');
        return publish(projection);
      },
      invalidate() {
        if (closed) return;
        generation++;
        publish(empty('UNLINKED_OBSERVATION'));
      },
      close() {
        if (closed) return;
        generation++;
        publish(empty('UNLINKED_OBSERVATION'));
        closed = true;
      },
    });
  }

  const api = Object.freeze({fingerprintObservation, projectEvidenceAdmission, createEvidenceAdmissionSession});
  root.IcarusEvidenceAdmission = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof globalThis === 'object' ? globalThis : this);
