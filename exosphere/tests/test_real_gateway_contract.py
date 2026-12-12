"""Contract tests against the REAL ICARUS mobile gateway, never an owner engine.

In the canonical Icarus checkout run:
    python -m unittest exosphere.tests.test_real_gateway_contract -v
"""
from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from icarus_mobile_gateway.server import make_server


class OfflineUpstream:
    def __init__(self):
        self.mutation_calls = 0

    def health(self):
        return {"ok": True}

    def snapshot(self):
        return {"cursor": "offline-test-cursor", "generated_at": time.time(),
                "status": {"assets": [{"symbol": "MNQ", "warm": True, "last_error": None}]},
                "audit": {"status": "test"}, "briefing": {}}

    def mobile_get(self, path, query):
        raise AssertionError("Observer must not reach arbitrary upstream GET: " + path)

    def mobile_post(self, path, body):
        self.mutation_calls += 1
        raise AssertionError("Observer must never reach upstream POST")


class GatewayObserverContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.upstream = OfflineUpstream()
        self.gateway = make_server('127.0.0.1', 0, data_dir=self.temp.name,
                                   pairing_secret='fixture-secret-is-long-enough',
                                   upstream=self.upstream, start_background=False)
        with self.gateway.gateway_context.cache._cond:
            self.gateway.gateway_context.cache._payload = self.upstream.snapshot()
        self.thread = threading.Thread(target=self.gateway.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.gateway.server_address[1]}'
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self):
        self.gateway.shutdown()
        self.gateway.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def request(self, method, path, token=None, body=None):
        headers = {'Accept': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        raw = None
        if body is not None:
            headers['Content-Type'] = 'application/json'
            raw = json.dumps(body).encode('utf-8')
        req = urllib.request.Request(self.base + path, method=method, data=raw, headers=headers)
        try:
            with self.opener.open(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def pair_observer(self):
        code, identity = self.request('POST', '/v1/observe/pair', body={
            'pairing_secret': 'fixture-secret-is-long-enough', 'device_name': 'EXOSPHERE test'})
        self.assertEqual(code, 201)
        self.assertTrue(identity['session_token'])
        self.assertTrue(identity['refresh_token'])
        return identity

    def test_verified_read_only_health_and_authentication(self):
        code, health = self.request('GET', '/healthz')
        self.assertEqual(code, 200)
        self.assertEqual(health['gateway'], 'icarus-mobile')
        self.assertEqual(health['api_version'], 1)
        self.assertIs(health['execution_mutations'], False)
        self.assertEqual(self.request('GET', '/v1/snapshot')[0], 401)
        session = self.pair_observer()
        code, snapshot = self.request('GET', '/v1/snapshot', token=session['session_token'])
        self.assertEqual(code, 200)
        self.assertEqual(snapshot['cursor'], 'offline-test-cursor')

    def test_observer_scope_denies_backtest_and_unlisted_upstream_routes(self):
        session = self.pair_observer()
        token = session['session_token']
        self.assertEqual(self.request('POST', '/v1/backtest', token=token, body={'asset':'MNQ'})[0], 403)
        self.assertEqual(self.request('GET', '/v1/notifications', token=token)[0], 403)
        self.assertEqual(self.request('GET', '/admin/status', token=token)[0], 403)
        self.assertEqual(self.upstream.mutation_calls, 0)

    def test_rotation_invalidates_old_refresh_and_revocation_invalidates_session(self):
        first = self.pair_observer()
        code, rotated = self.request('POST', '/v1/session', body={
            'device_id': first['device_id'], 'refresh_token': first['refresh_token']})
        self.assertEqual(code, 200)
        self.assertNotEqual(rotated['refresh_token'], first['refresh_token'])
        self.assertEqual(self.request('POST', '/v1/session', body={
            'device_id': first['device_id'], 'refresh_token': first['refresh_token']})[0], 401)
        code, result = self.request('POST', '/v1/revoke', token=rotated['session_token'], body={})
        self.assertEqual(code, 200)
        self.assertIs(result['revoked'], True)
        self.assertEqual(self.request('GET', '/v1/snapshot', token=rotated['session_token'])[0], 401)


if __name__ == '__main__':
    unittest.main()
