"""Background loops must not hide a failed pass.

Both workers below intentionally absorb an unexpected failure so the process
stays fail-closed, but they used to do it with ``except Exception: pass``. A
silent loop is indistinguishable from a healthy idle one, so the failure is now
logged (WARNING) while the loop keeps running and the call still returns.
"""
from __future__ import annotations

import asyncio
import logging
import time


def test_brain_sync_loop_logs_and_survives_a_failed_pass(tmp_path, caplog, monkeypatch):
    from icarus_engine.research_brain_sync import BrainResearchSync

    sync = BrainResearchSync(tmp_path, interval_seconds=10)
    calls: list[int] = []

    def boom() -> None:
        calls.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(sync, "sync_once", boom)
    with caplog.at_level(logging.WARNING, logger="icarus_engine.research_brain_sync"):
        sync.start()
        deadline = time.monotonic() + 3
        while not calls and time.monotonic() < deadline:
            time.sleep(0.01)
        sync.close()

    assert calls, "the background loop did not run"
    assert any(
        "brain research sync pass failed" in record.message for record in caplog.records
    ), "a failed sync pass must be observable in the log"


def test_gateway_recovery_loop_logs_a_failed_pass(caplog):
    from icarus_engine.intelligence_gateway import (
        GatewayConfig,
        IntelligenceGatewayService,
    )

    async def scenario() -> None:
        service = IntelligenceGatewayService(
            executor=object(),
            config=GatewayConfig(recovery_seconds=0.01),
        )

        async def boom(*, now: str) -> None:
            raise RuntimeError("recover failed")

        service.recover_expired = boom  # type: ignore[method-assign]
        task = asyncio.create_task(service._recovery_loop())
        await asyncio.sleep(0.05)
        task.cancel()
        await task  # the loop treats cancellation as shutdown and returns

    with caplog.at_level(logging.WARNING, logger="icarus_engine.intelligence_gateway"):
        asyncio.run(scenario())

    assert any(
        "gateway recovery pass failed" in record.message for record in caplog.records
    ), "a failed recovery pass must be observable in the log"
