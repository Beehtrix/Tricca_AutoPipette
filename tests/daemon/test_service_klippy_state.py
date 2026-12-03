"""Klippy's own state rides the run status (issue #258).

A shut-down or disconnected Klippy sends no updates, so clients need to be
told rather than keep showing the last homed state.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fakes.fake_moonraker_state import FakeMoonrakerState
from fakes.fake_websocket_client import FakeWebSocketClient

from tricca_autopipette.daemon.service import AutoPipetteService


@pytest.fixture
def svc(service: AutoPipetteService) -> Iterator[AutoPipetteService]:
    service.client = FakeWebSocketClient()  # type: ignore[assignment]
    service._loop = asyncio.new_event_loop()
    yield service
    service._loop.close()


def test_status_reports_klippys_state_and_message(svc: AutoPipetteService) -> None:
    state = cast("FakeMoonrakerState", svc.moonraker_state)
    state.klippy_state, state.klippy_message = "shutdown", "MCU 'mcu' shutdown"

    status = svc.status_dict()

    assert status["klippy_state"] == "shutdown"
    assert status["klippy_message"] == "MCU 'mcu' shutdown"


def test_a_klippy_state_change_is_pushed(svc: AutoPipetteService) -> None:
    pushes: list[dict[str, Any]] = []
    svc.set_broadcast_callback(
        lambda method, params: (
            pushes.append(params) if method == "notify_run_status" else None
        )
    )
    svc.connect()

    cast("FakeMoonrakerState", svc.moonraker_state).set_klippy_state(
        "shutdown", "Emergency stop"
    )
    assert svc._loop is not None
    svc._loop.run_until_complete(asyncio.sleep(0.01))

    assert pushes[-1]["klippy_state"] == "shutdown"
    assert pushes[-1]["klippy_message"] == "Emergency stop"


def test_without_moonraker_klippys_state_is_unknown(
    svc: AutoPipetteService,
) -> None:
    # Issue #303: `tapd --no-connect` never hears from Klippy.
    svc.moonraker_state = None

    status = svc.status_dict()

    assert status["klippy_state"] == "unknown"
