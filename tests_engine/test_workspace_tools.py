import pytest
from types import SimpleNamespace

from tests_engine.test_command_center_routes import engine


def test_expansion_preserves_inputs_and_chart_and_skips_already_complete():
    from icarus_engine.workspace_tools import expand
    from icarus_engine.workspace_universe import dashboard_assets
    calls = []
    selected = {'cc1':['NQ'], 'cc2':dashboard_assets()}
    def request(path, body=None):
        calls.append((path, body))
        key = path.split('/')[-1]
        if body is not None:
            assert set(body) == {'assets'}
            selected[key] = body['assets']
            return {'ok':True}
        return {'mode':'concurrent_paper','runtime_feed_mode':'file','execution_authorized':False,
                'profile':{'id':key,'assets':selected[key],'runtime_available':True},
                'available_assets':[{'symbol':symbol,'selectable':True} for symbol in dashboard_assets()]}
    assert expand(request, ['cc1','cc2']) == {'cc1':'EXPANDED','cc2':'ALREADY_COMPLETE'}
    assert sum(body is not None for _,body in calls) == 1
    assert selected['cc1'] == dashboard_assets()


@pytest.mark.parametrize('mutate', [
    lambda row: row.update(mode='live'),
    lambda row: row.update(execution_authorized=True),
    lambda row: row.update(runtime_feed_mode='databento'),
    lambda row: row['profile'].update(id='cc4'),
    lambda row: row['profile'].update(runtime_available=False),
    lambda row: row['available_assets'][0].update(selectable=False),
])
def test_expansion_rejects_unsafe_or_unavailable_runtime_without_mutation(mutate):
    from icarus_engine.workspace_tools import expand
    from icarus_engine.workspace_universe import dashboard_assets
    writes = []
    row={'mode':'concurrent_paper','runtime_feed_mode':'file','execution_authorized':False,
         'profile':{'id':'cc1','assets':['NQ'],'runtime_available':True},
         'available_assets':[{'symbol':symbol,'selectable':True} for symbol in dashboard_assets()]}
    mutate(row)
    def request(path,body=None):
        if body is not None: writes.append(body)
        return row
    with pytest.raises(RuntimeError): expand(request,['cc1'])
    assert writes == []


def test_expansion_does_not_claim_success_when_server_retains_old_assets():
    from icarus_engine.workspace_tools import expand
    from icarus_engine.workspace_universe import dashboard_assets
    def request(path,body=None):
        if body is not None:return {'ok':True}
        return {'mode':'concurrent_paper','runtime_feed_mode':'file','execution_authorized':False,
                'profile':{'id':'cc1','assets':['NQ'],'runtime_available':True},
                'available_assets':[{'symbol':symbol,'selectable':True} for symbol in dashboard_assets()]}
    with pytest.raises(RuntimeError,match='readback'): expand(request,['cc1'])


def test_profile_identifiers_are_bounded_before_requests():
    from icarus_engine.workspace_tools import expand
    with pytest.raises(ValueError):expand(lambda *_:pytest.fail('no requests'),['../cc5'])


def test_local_requests_use_real_runtime_and_authentication(engine):
    from icarus_engine.workspace_tools import request
    srv, _ = engine
    state = request(srv.server_port, 'owner-test', '/api/command-centers/cc1')
    assert state['profile']['id'] == 'cc1'
    assert state['runtime_feed_mode'] == 'file'
    with pytest.raises(RuntimeError, match='401'):
        request(srv.server_port, 'invalid-token', '/api/engine-control')


def test_restart_refuses_to_claim_an_occupied_engine_port(engine, monkeypatch, tmp_path):
    from icarus_engine import workspace_tools
    srv, _ = engine
    monkeypatch.setattr(workspace_tools.subprocess, 'run', lambda *args,**kwargs:None)
    monkeypatch.setattr(workspace_tools.subprocess, 'Popen', lambda *_args,**_kwargs:pytest.fail('must not spawn'))
    with pytest.raises(RuntimeError, match='occupied'):
        workspace_tools.restart(SimpleNamespace(root=str(tmp_path),port=srv.server_port,token='owner-test',keep_selection=False))

def test_restart_refuses_a_probe_timeout_while_the_port_is_still_bound(tmp_path, monkeypatch):
    import socket
    from icarus_engine import workspace_tools
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    class Unresponsive:
        def __init__(self, *args, **kwargs): pass
        def request(self, *args, **kwargs): raise TimeoutError("probe deadline")
        def close(self): pass
    monkeypatch.setattr(workspace_tools, "HTTPConnection", Unresponsive)
    monkeypatch.setattr(workspace_tools.subprocess, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(workspace_tools.subprocess, "Popen", lambda *_args, **_kwargs: pytest.fail("must not spawn"))
    try:
        with pytest.raises(RuntimeError, match="occupied"):
            workspace_tools.restart(SimpleNamespace(root=str(tmp_path), port=listener.getsockname()[1],
                                                    token="owner-test", keep_selection=False))
    finally:
        listener.close()


def test_restart_proceeds_after_a_closed_port_timeout_when_the_bind_proves_it_free(tmp_path, monkeypatch):
    import socket
    from icarus_engine import workspace_tools
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    class ClosedPort:
        def __init__(self, *args, **kwargs): pass
        def request(self, *args, **kwargs): raise TimeoutError("Windows closed-loopback timeout")
        def close(self): pass
    spawned = []
    def popen(*args, **kwargs):
        spawned.append(args)
        raise RuntimeError("spawn reached")
    monkeypatch.setattr(workspace_tools, "HTTPConnection", ClosedPort)
    monkeypatch.setattr(workspace_tools.subprocess, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(workspace_tools.subprocess, "Popen", popen)
    with pytest.raises(RuntimeError, match="spawn reached"):
        workspace_tools.restart(SimpleNamespace(root=str(tmp_path), port=free_port,
                                                token="owner-test", keep_selection=False))
    assert spawned
