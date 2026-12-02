# Grok (xAI) — 2026-09-22.
import os
import stat

import pytest
from icarus_plant import schwab
from icarus_plant.schwab import orders_unlocked, request

def test_orders_locked_by_default():
    assert orders_unlocked() is False

def test_orders_post_blocked():
    with pytest.raises(PermissionError):
        request("POST", "https://api.schwabapi.com/trader/v1/accounts/HASH/orders")

def test_preview_blocked():
    with pytest.raises(PermissionError):
        request("POST", "https://api.schwabapi.com/trader/v1/accounts/HASH/previewOrder")


@pytest.mark.skipif(os.name == "nt", reason="Windows does not expose POSIX mode bits")
def test_exchange_code_stores_a_private_atomic_token(tmp_path, monkeypatch):
    monkeypatch.setattr(schwab, "_post_token", lambda data: {
        "access_token": "access", "refresh_token": "refresh",
    })
    path = schwab.exchange_code("authorization-code", root=str(tmp_path))
    assert path == tmp_path / "secrets" / "schwab_token.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert not list(path.parent.glob(".*.tmp"))


@pytest.mark.skipif(os.name == "nt", reason="Windows does not expose POSIX mode bits")
def test_load_token_upgrades_legacy_permissions(tmp_path):
    path = schwab.token_path(str(tmp_path))
    path.write_text('{"access_token": "legacy"}', encoding="utf-8")
    os.chmod(path, 0o666)
    assert schwab.load_token(str(tmp_path))["access_token"] == "legacy"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
