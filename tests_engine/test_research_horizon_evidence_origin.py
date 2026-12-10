"""Runs the actual native Horizon origin UI assertions inside the Verify research chunk.

No upstream network, market data or engine runtime work is done.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')
JS_TEST = ROOT / 'tests_engine' / 'test_horizon_evidence_origin_ui.cjs'
EXPERIENCE = ROOT / 'icarus_engine' / 'experience-ui.js'


@pytest.mark.skipif(NODE is None, reason='Optional Node.js is unavailable')
def test_native_horizon_source_qualification_node_contract():
    result = subprocess.run([NODE, '--test', '--test-reporter=tap', str(JS_TEST)], cwd=ROOT,
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert '# fail 0' in result.stdout
    if (ROOT / 'icarus_engine' / 'workspace-client.js').is_file():
        assert '# skipped 0' in result.stdout, 'The full native source and client must be exercised'
    else:
        assert '# skipped 1' in result.stdout, 'Only the absent full-checkout client contract may skip locally'


@pytest.mark.skipif(NODE is None, reason='Optional Node.js is unavailable')
def test_pinned_python_releases_are_accepted_by_actual_native_browser_projection():
    try:
        from icarus_engine.blackbox import snapshot
    except ImportError:
        pytest.skip('Full native ICARUS modules not present in this local isolated checkout')
    native = snapshot()
    assert native['status'] == 'AVAILABLE'
    assert native['horizon']['status'] == 'AVAILABLE'
    source = r'''
const fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const s=fs.readFileSync(process.argv[1],'utf8');
const mark='/* ICARUS Horizon: read-only, source-qualified frozen research receipt observer.';
if(!s.includes(mark))throw new Error('native module missing');
const world={module:{exports:{}},TextEncoder,crypto:crypto.webcrypto};
vm.runInNewContext(s.slice(s.lastIndexOf(mark)),world);
(async()=>{const data=JSON.parse(fs.readFileSync(0,'utf8'));
const r=await world.module.exports.validateResearchSnapshot(data,world);
if(r.status!=='FROZEN_RECEIPT_VERIFIED'||r.linkage!=='UNLINKED_OBSERVATION'||
   r.execution_authorized!==false||r.production_decision_authorized!==false)
  throw new Error('native frozen receipt qualification failed: '+JSON.stringify(r));
console.log(r.status);})().catch(error=>{console.error(error);process.exitCode=1});
'''
    result = subprocess.run([NODE, '-e', source, str(EXPERIENCE)], input=json.dumps(native),
                            cwd=ROOT, text=True, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == 'FROZEN_RECEIPT_VERIFIED'
