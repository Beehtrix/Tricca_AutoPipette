"""Restart firmware: recover Klipper from a shutdown (issue #272).

After an emergency stop or an MCU fault Klipper sits in ``shutdown`` until
someone sends a firmware restart. ``firmware_restart`` sends Moonraker's
``printer.firmware_restart`` (not ``printer.restart``, Klipper's soft
RESTART). The RPC bypasses the dispatch lock like ``run.stop``, and the
restart is refused while a protocol run is active, where it would kill it.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fakes.fake_websocket_client import FakeWebSocketClient

from tricca_autopipette.daemon.control_server import ControlServer
from tricca_autopipette.daemon.service import AutoPipetteService, RunStatus


@pytest.fixture
def client(service: AutoPipetteService) -> FakeWebSocketClient:
    fake = FakeWebSocketClient()
    service.client = fake  # type: ignore[assignment]
    return fake


def test_sends_printer_firmware_restart(
    service: AutoPipetteService, client: FakeWebSocketClient
) -> None:
    result = service.firmware_restart()

    assert result.ok is True
    assert [r["method"] for r in client.sent_requests] == ["printer.firmware_restart"]


def test_raises_when_disconnected(service: AutoPipetteService) -> None:
    with pytest.raises(RuntimeError, match="not connected"):
        service.firmware_restart()


def test_refused_while_a_run_is_active(
    service: AutoPipetteService, client: FakeWebSocketClient
) -> None:
    service._current = RunStatus(status="running", filename="a.pipette")

    result = service.firmware_restart()

    assert result.ok is False
    assert result.data == {"reason": "run_active"}
    assert client.sent_requests == []


def test_rpc_does_not_wait_for_the_dispatch_lock(
    service: AutoPipetteService, client: FakeWebSocketClient
) -> None:
    """It must work while something holds the lock (a stuck command)."""
    server = ControlServer(service)

    async def call_while_locked() -> Any:
        async with service._lock:
            return await asyncio.wait_for(
                server._call("util.firmware_restart", {}), timeout=1
            )

    result = asyncio.run(call_while_locked())

    assert result["ok"] is True
    assert client.sent_requests[0]["method"] == "printer.firmware_restart"
