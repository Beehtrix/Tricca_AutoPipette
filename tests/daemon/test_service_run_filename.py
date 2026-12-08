"""Every run status names its protocol (issue #275).

``run.status`` and each ``notify_run_status`` carry the protocol's path as
``protocols.list`` gives it, from the start of the run to its outcome, so a
reloaded kiosk and a run started from ``tap`` both show what ran.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fakes.fake_moonraker_state import FakeMoonrakerState
from fakes.fake_websocket_client import FakeWebSocketClient

from tricca_autopipette.core.pipette_constants import DefaultPaths
from tricca_autopipette.daemon.service import AutoPipetteService

NAME = "examples/a.pipette"


@pytest.fixture
def pushes(
    service: AutoPipetteService, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> list[dict[str, Any]]:
    (tmp_path / "examples").mkdir()
    (tmp_path / NAME).write_text("move 10 20 5\n")
    monkeypatch.setattr(DefaultPaths, "DIR_PROTOCOL", tmp_path)
    monkeypatch.setattr(DefaultPaths, "DIR_LOCAL_PROTOCOL", tmp_path / "none")
    assert isinstance(service.moonraker_state, FakeMoonrakerState)
    service.moonraker_state.set_homed(True)
    service.client = FakeWebSocketClient()  # type: ignore[assignment]
    seen: list[dict[str, Any]] = []
    service.set_broadcast_callback(
        lambda method, params: (
            seen.append(params) if method == "notify_run_status" else None
        )
    )
    return seen


@pytest.mark.parametrize(
    ("end", "status"),
    [("complete", "done"), ("cancelled", "error"), ("error", "error")],
)
def test_the_filename_rides_every_push_to_the_outcome(
    service: AutoPipetteService, pushes: list[dict[str, Any]], end: str, status: str
) -> None:
    async def go() -> None:
        with patch.object(service, "upload_and_execute_gcode"):
            await service.start_run(NAME)
            for _ in range(300):
                if service._handed_off:
                    break
                await asyncio.sleep(0.01)
            assert service._handed_off
            await service._apply_print_state_change("printing")
            await service._apply_print_state_change(end)

    asyncio.run(go())

    assert pushes[-1]["status"] == status
    assert {p["filename"] for p in pushes} == {NAME}
    assert service.get_status().to_dict()["filename"] == NAME
