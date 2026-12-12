"""Browser weapon transport constraints and deterministic queue behavior."""
from datetime import datetime, timedelta, timezone
import pytest
from icarus_operational_arsenal.contracts import Grant, ScopeDenied
from icarus_operational_arsenal.browser_queue import BrowserJobQueue


def grant(origin, *caps, mutate=True):
    return Grant("browser-owner",frozenset(caps),origin,
                 (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),16,mutate)


def test_queue_executes_only_selected_origin(tmp_path):
    q=BrowserJobQueue(tmp_path/"browser.sqlite")
    target="https://example.test"
    queued=q.enqueue("mission-9","operation-1",target,"dom.fill","#name","Ada",grant(target,"dom.fill"))
    assert queued["state"]=="queued"
    assert q.claim("https://another.test") is None
    claimed=q.claim(target)
    assert claimed["operation_id"]=="operation-1"
    assert claimed["action"]=="dom.fill"
    assert q.complete("operation-1",{"status":"ok","value":"Ada"})["state"]=="succeeded"
    assert q.get("operation-1")["result"]["value"]=="Ada"


def test_invalid_origin_and_missing_mutation_grant(tmp_path):
    q=BrowserJobQueue(tmp_path/"q.sqlite")
    g=grant("https://example.test","dom.click",mutate=False)
    with pytest.raises(ScopeDenied):q.enqueue("m","op","https://example.test","dom.click","button",None,g)
    with pytest.raises(ValueError,match="origin"):
        q.enqueue("m","op2","javascript:alert(1)","dom.read","body",None,grant("javascript:alert(1)","dom.read"))
    with pytest.raises(ScopeDenied):
        q.enqueue("m","op3","https://evil.test","dom.read","body",None,grant("https://example.test","dom.read"))


def test_duplicate_browser_operation_is_idempotent_but_conflicts_on_change(tmp_path):
    q=BrowserJobQueue(tmp_path/"q.sqlite")
    g=grant("https://example.test","dom.click")
    a=q.enqueue("m","op","https://example.test","dom.click","#ok",None,g)
    assert q.enqueue("m","op","https://example.test","dom.click","#ok",None,g)==a
    with pytest.raises(ValueError,match="conflicting"):
        q.enqueue("m","op","https://example.test","dom.click","#different",None,g)


def test_leased_browser_action_becomes_unknown_not_silently_replayed(tmp_path):
    q=BrowserJobQueue(tmp_path/"q.sqlite")
    target="https://example.test"
    q.enqueue("m","op",target,"dom.click","#ok",None,grant(target,"dom.click"))
    assert q.claim(target)["state"]=="leased"
    assert q.claim(target) is None
    assert q.interrupt("op")["state"]=="outcome_unknown"
    assert q.claim(target) is None


def test_unsupported_actions_and_bad_selectors_refused(tmp_path):
    q=BrowserJobQueue(tmp_path/"q.sqlite")
    target="https://example.test"
    g=grant(target,"dom.click","dom.eval")
    with pytest.raises(ValueError,match="action"):
        q.enqueue("m","op",target,"dom.eval","body",None,g)
    with pytest.raises(ValueError,match="selector"):
        q.enqueue("m","op2",target,"dom.click","",None,g)
