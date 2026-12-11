from pathlib import Path
import subprocess
import sys
import time

import pytest

from icarus_engine import nt_sim101_ticket as ui


def test_receipt_distinguishes_handoff_from_observation():
    assert "sent to NinjaTrader" in ui.describe(dict(action="place", ok=True, dispatch="sent"))
    assert "unconfirmed" in ui.describe(dict(action="place", ok=False, dispatch="unknown"))
    assert "was not sent" in ui.describe(dict(action="cancel", ok=False, cancel_dispatch="not_sent"))
    unseen = ui.describe(dict(action="status", ok=True, observed=False, last_observation={"broker_state": "Filled"}))
    assert "not reported" in unseen and "Filled" not in unseen
    observed = ui.describe(dict(action="status", ok=True, observed=True, broker_state="Filled",
                                filled=1, avg_fill_price=5400.25, position=-1))
    assert "NinjaTrader order state: Filled" in observed and "Average fill price: 5400.25" in observed


def test_subprocess_receipt_identity(monkeypatch):
    def child(argv, **kwargs):
        assert argv == [sys.executable, "-m", "icarus_engine.nt_sim101", "preflight"]
        assert Path(kwargs["cwd"]).is_dir()
        return subprocess.CompletedProcess(argv, 0, '{"ok":true,"action":"place","account":"Sim101"}', "")
    monkeypatch.setattr(subprocess, "run", child)
    with pytest.raises(RuntimeError, match="inconsistent receipt"):
        ui.call_cli(["preflight"])


@pytest.fixture(scope="module")
def desktop():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Desktop unavailable: {exc}")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def window(desktop):
    import tkinter as tk
    child = tk.Toplevel(desktop)
    child.withdraw()
    yield child
    child.destroy()


def settle(ticket):
    end = time.monotonic() + 5
    while ticket.busy and time.monotonic() < end:
        ticket.root.update()
        time.sleep(0.01)
    assert not ticket.busy


def test_ticket_stable_retry_confirmation_and_lookup(window):
    calls, prompts = [], []
    approved = False

    def confirm(title, detail):
        prompts.append((title, detail))
        return approved

    def fake(args):
        calls.append(args)
        if args[0] == "place":
            raise TimeoutError("No response")
        return dict(action=args[0], ok=True, observed=True, broker_state="Working", side="BUY",
                    instrument="MES 03-27", limit_price="5300.25", cancel_dispatch="sent")

    ticket = ui.Ticket(window, run=fake, confirm=confirm)
    ticket.instrument.set("mes 03-27")
    ticket.price.set("5300.25")
    key = ticket.request.get()
    ticket.place.invoke()
    assert calls == [] and "BUY 1 MES 03-27" in prompts[-1][1]
    approved = True
    ticket.place.invoke()
    ticket.place.invoke()
    settle(ticket)
    assert len(calls) == 1 and key in calls[0] and calls[0][-1] == "--submit"
    assert ticket.locked and "unconfirmed" in ticket.result.get()
    ticket.place.invoke()
    settle(ticket)
    assert calls[1] == calls[0]
    ticket.new.invoke()
    assert ticket.request.get() != key and ticket.lookup.get() == key and not ticket.locked
    ticket.lookup.set("previous-id")
    approved = False
    ticket.cancel.invoke()
    settle(ticket)
    assert calls[-1] == ["status", "--request-id", "previous-id"]
    assert "Working" in prompts[-1][1] and "5300.25" in prompts[-1][1]
    approved = True
    ticket.cancel.invoke()
    settle(ticket)
    assert calls[-2:] == [["status", "--request-id", "previous-id"], ["cancel", "--request-id", "previous-id", "--submit"]]
    ticket.position.invoke()
    settle(ticket)
    assert calls[-1] == ["position", "--instrument", "MES 03-27"]


def test_unobserved_order_does_not_offer_cancel(window):
    calls = []
    def lookup(args):
        calls.append(args)
        return dict(action="status", ok=True, observed=False)
    ticket = ui.Ticket(window, run=lookup, confirm=lambda *args: pytest.fail("Unexpected confirmation"))
    ticket.lookup.set("previous-id")
    ticket.cancel.invoke()
    settle(ticket)
    assert calls == [["status", "--request-id", "previous-id"]]
