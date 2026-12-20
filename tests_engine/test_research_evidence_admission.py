"""Read-only evidence admission. Deliberately synthetic and offline."""
import copy

import pytest

from icarus_engine import research_evidence_admission as e


H = 'a' * 64
G = 'b' * 64
S = 'c' * 64
R = 'd' * 64


def observation(**overrides):
    o = {
        'version': 'icarus-observation-v1',
        'workspace': 'Main',
        'engine_epoch': 'engine-12',
        'configuration_sha256': H,
        'session_scope_sha256': G,
        'cursor_ms': 5000,
        'equity_observation_sha256': S,
    }
    o.update(overrides)
    return o


def claim(obs=None, **overrides):
    obs = observation() if obs is None else obs
    c = {
        'version': 'icarus-research-link-v1',
        'observation_sha256': e.canonical_sha256(obs),
        'workspace': obs['workspace'],
        'engine_epoch': obs['engine_epoch'],
        'configuration_sha256': obs['configuration_sha256'],
        'session_scope_sha256': obs['session_scope_sha256'],
        'cursor_ms': obs['cursor_ms'],
        'research_receipt_sha256': R,
        'research_repo': 'reppiks490/Icarus',
        'research_commit': 'e' * 40,
        'decision_id': 'synthetic_case_1',
        'decision_ms': 4900,
        'issued_ms': 5100,
        'expires_ms': 7000,
        'evidence_grade': 'SYNTHETIC_FIXTURE',
    }
    c.update(overrides)
    return c


def evaluate(o=None, c=None, *, trusted=True, now_ms=6000):
    o = observation() if o is None else o
    c = claim(o) if c is None else c
    return e.evaluate(o, c, trusted_claim_sha256=e.canonical_sha256(c) if trusted else None, now_ms=now_ms)


def test_canonical_hash_independent_of_key_insertion_order():
    o = observation()
    assert e.canonical_sha256(o) == e.canonical_sha256(dict(reversed(list(o.items()))))
    assert e.canonical_sha256(o) != e.canonical_sha256(observation(cursor_ms=5001))


def test_unlinked_default_and_no_runtime_authority():
    result = e.evaluate(observation())
    assert result['status'] == 'UNLINKED_OBSERVATION'
    assert result['execution_authorized'] is False
    assert result['production_decision_authorized'] is False
    assert 'research_receipt_sha256' not in result


def test_valid_synthetic_claim_only_links_for_presentation():
    o = observation()
    c = claim(o)
    r = evaluate(o, c)
    assert r['status'] == 'LINKED_RESEARCH_ONLY'
    assert r['observation_sha256'] == e.canonical_sha256(o)
    assert r['research_receipt_sha256'] == R
    assert r['evidence_grade'] == 'SYNTHETIC_FIXTURE'
    assert r['research_repo'] == 'reppiks490/Icarus'
    assert r['execution_authorized'] is False
    assert r['production_decision_authorized'] is False


def test_untrusted_claim_is_not_promoted_by_correct_shape_or_receipt():
    r = evaluate(trusted=False)
    assert r['status'] == 'UNVERIFIED_CANDIDATE'
    assert 'research_receipt_sha256' not in r


def test_tampered_claim_cannot_pass_trusted_whole_claim_digest():
    o = observation()
    c = claim(o)
    trusted = e.canonical_sha256(c)
    modified = copy.deepcopy(c)
    modified['decision_id'] = 'synthetic_case_other'
    r = e.evaluate(o, modified, trusted_claim_sha256=trusted, now_ms=6000)
    assert r['status'] == 'UNTRUSTED_CLAIM'
    assert 'research_receipt_sha256' not in r


@pytest.mark.parametrize('key,value', [
    ('workspace', 'CC1'),
    ('engine_epoch', 'engine-13'),
    ('configuration_sha256', 'f' * 64),
    ('session_scope_sha256', 'f' * 64),
    ('cursor_ms', 5001),
])
def test_changed_observation_context_blocks_stale_claim(key, value):
    old = observation()
    c = claim(old)
    r = e.evaluate(observation(**{key: value}), c, trusted_claim_sha256=e.canonical_sha256(c), now_ms=6000)
    assert r['status'] == 'CONTEXT_MISMATCH'


def test_changed_equity_envelope_blocks_hash_mismatch():
    c = claim(observation())
    r = e.evaluate(observation(equity_observation_sha256='f' * 64), c,
                   trusted_claim_sha256=e.canonical_sha256(c), now_ms=6000)
    assert r['status'] == 'OBSERVATION_MISMATCH'


def test_observation_hash_must_match_even_with_matching_scope():
    c = claim(observation(), observation_sha256='0' * 64)
    assert evaluate(c=c)['status'] == 'OBSERVATION_MISMATCH'


def test_future_issuance_and_expiration_fail_closed():
    assert evaluate(now_ms=5099)['status'] == 'NOT_YET_ISSUED'
    assert evaluate(now_ms=7001)['status'] == 'EXPIRED_CLAIM'
    assert evaluate(now_ms=7000)['status'] == 'LINKED_RESEARCH_ONLY'
    assert evaluate(now_ms=None)['status'] == 'CLOCK_UNAVAILABLE'


def test_decision_after_cursor_is_not_linked():
    assert evaluate(c=claim(decision_ms=5001))['status'] == 'TEMPORAL_MISMATCH'


@pytest.mark.parametrize('invalid', [
    {'cursor_ms': True},
    {'cursor_ms': -1},
    {'cursor_ms': 2**53},
    {'workspace': 'CC5'},
    {'workspace': ' main '},
    {'engine_epoch': ''},
    {'engine_epoch': 'x' * 90},
    {'configuration_sha256': 'A' * 64},
    {'session_scope_sha256': 'x'},
    {'equity_observation_sha256': None},
])
def test_invalid_observations_are_rejected(invalid):
    assert e.evaluate(observation(**invalid))['status'] == 'INVALID_OBSERVATION'


def test_missing_and_extra_fields_fail_closed():
    o = observation()
    del o['session_scope_sha256']
    assert e.evaluate(o)['status'] == 'INVALID_OBSERVATION'
    o = observation(extraneous='yes')
    assert e.evaluate(o)['status'] == 'INVALID_OBSERVATION'
    c = claim(); c['new_unsafe_field'] = 1
    assert e.evaluate(observation(), c, trusted_claim_sha256=e.canonical_sha256(c), now_ms=6000)['status'] == 'INVALID_CLAIM'


@pytest.mark.parametrize('invalid', [
    {'research_repo': 'elsewhere/repo'},
    {'research_commit': 'short'},
    {'research_receipt_sha256': 'x'},
    {'evidence_grade': 'PRODUCTION_VALIDATED'},
    {'evidence_grade': None},
    {'decision_id': '../foo'},
    {'decision_ms': True},
    {'expires_ms': 5000},
    {'issued_ms': 7001},
])
def test_invalid_claim_values_rejected(invalid):
    assert evaluate(c=claim(**invalid))['status'] == 'INVALID_CLAIM'


def test_non_dict_and_noncanonical_inputs_fail_closed():
    assert e.evaluate([])['status'] == 'INVALID_OBSERVATION'
    assert e.evaluate(observation(), [])['status'] == 'INVALID_CLAIM'
    with pytest.raises(ValueError):
        e.canonical_sha256({'bad': float('nan')})
    with pytest.raises(ValueError):
        e.canonical_sha256({1: 'not a string key'})


def test_wrong_trusted_digest_and_invalid_clock_cannot_link():
    o = observation(); c = claim(o)
    assert e.evaluate(o, c, trusted_claim_sha256='f' * 64, now_ms=6000)['status'] == 'UNTRUSTED_CLAIM'
    assert e.evaluate(o, c, trusted_claim_sha256=e.canonical_sha256(c), now_ms=True)['status'] == 'CLOCK_UNAVAILABLE'


def test_python_and_browser_hashes_agree_across_workspace_contexts():
    import json
    import shutil
    import subprocess
    from pathlib import Path
    if not shutil.which('node'):
        pytest.skip('Node.js unavailable')
    js = Path(__file__).resolve().parents[1] / 'icarus_engine' / 'evidence-admission.js'
    fixtures = [
        observation(),
        observation(workspace='CC4', cursor_ms=2**53-1, engine_epoch='live:2026-12-09'),
        observation(configuration_sha256='0' * 64, session_scope_sha256='f' * 64),
    ]
    source = (
        "const m=require(process.argv[1]);"
        "(async()=>{for(const o of JSON.parse(process.argv[2]))"
        "console.log(await m.fingerprintObservation(o))})().catch(e=>{console.error(e);process.exit(1)})"
    )
    r = subprocess.run(['node', '-e', source, str(js), json.dumps(fixtures)],
                       text=True, capture_output=True, timeout=5, check=True)
    assert r.stdout.splitlines() == [e.canonical_sha256(o) for o in fixtures]


def test_browser_adapter_node_suite_when_node_available():
    """Run the JS security contract in hosted Python suites that provide Node."""
    import shutil
    import subprocess
    from pathlib import Path
    if not shutil.which('node'):
        pytest.skip('Node.js is optional in Python-only verification chunks')
    test_file = Path(__file__).resolve().with_name('test_evidence_admission_js.cjs')
    run = subprocess.run(['node', '--test', str(test_file)],
                         capture_output=True, text=True, timeout=15, check=False)
    assert run.returncode == 0, run.stdout + '\n' + run.stderr
