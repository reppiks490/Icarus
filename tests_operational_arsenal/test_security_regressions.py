"""Security regressions for the versioned tool adapter and fixture application."""
import urllib.request

import pytest

from icarus_operational_arsenal.adapters import HttpApplicationAdapter, AdapterError
from icarus_operational_arsenal.fixture_app import make_fixture_server


def manifest():
    return {"schema_version":"icarus-app-adapter-v1", "adapter_id":"fixture", "version":"1.0.0",
            "operations":{"project.create":{"method":"POST","path":"/v1/projects"}}}


def test_adapter_ignores_ambient_http_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:8888")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:8888")
    def fail_ambient_proxy_lookup():
        raise AssertionError("ambient proxy settings must not be consulted")
    monkeypatch.setattr(urllib.request,"getproxies",fail_ambient_proxy_lookup)
    adapter=HttpApplicationAdapter("http://127.0.0.1:12345","test-key",manifest())
    proxy_handlers=[h for h in adapter.opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert all(h.proxies=={} for h in proxy_handlers)


def test_operation_id_cannot_be_reused_with_changed_effect(tmp_path):
    import threading
    server=make_fixture_server(tmp_path/"app.sqlite",api_key="test-key")
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        adapter=HttpApplicationAdapter(f"http://127.0.0.1:{server.server_port}","test-key",manifest())
        first=adapter.invoke("project.create",{"name":"First"},"same-operation-id")
        assert adapter.invoke("project.create",{"name":"First"},"same-operation-id")==first
        with pytest.raises(AdapterError,match="HTTP 409"):
            adapter.invoke("project.create",{"name":"Changed"},"same-operation-id")
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)


def test_command_gateway_ignores_ambient_http_proxy(monkeypatch):
    from icarus_operational_arsenal.gateway_bridge import CommandGatewayClient
    monkeypatch.setenv('HTTP_PROXY','http://127.0.0.1:8888')
    monkeypatch.setenv('http_proxy','http://127.0.0.1:8888')
    def refuse_proxy_lookup():
        raise AssertionError('gateway must never inherit ambient proxy rules')
    monkeypatch.setattr(urllib.request,'getproxies',refuse_proxy_lookup)
    client=CommandGatewayClient('http://127.0.0.1:8018','test-only')
    handlers=[h for h in client._opener.handlers if isinstance(h,urllib.request.ProxyHandler)]
    assert all(h.proxies=={} for h in handlers)
