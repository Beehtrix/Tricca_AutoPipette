"""Real-browser coverage of the Run page's protocol name and layout.

The name comes from the daemon's run status (issue #275), so a reload mid-run
and a run started from `tap` both show it, and the last run stays named until
another protocol is loaded. Every run state fits the 5" panel with the deck
camera on, without scrolling (issue #276).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("playwright")

from fakes.fake_websocket_client import FakeWebSocketClient
from playwright.sync_api import Page, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.daemon.service import RunStatus

STREAM = "http://127.0.0.1:9/webcam/?action=stream"
LONG = "Paused: " + "Load the second source plate, check the waste level, then " * 3


def _push(plane: LiveControlPlane, **changes: Any) -> None:
    fields: dict[str, Any] = {
        "status": "running",
        "message": "Running examples/b.pipette",
        "run_id": "r1",
        "filename": "examples/b.pipette",
        "started": True,
        "progress": 0.42,
    }
    plane.service._current = RunStatus(**{**fields, **changes})
    plane.service._broadcast_status()


def test_a_reload_mid_run_names_the_running_protocol(
    page: Page, live_kiosk_server: LiveKioskServer, live_control_plane: LiveControlPlane
) -> None:
    # Started from tap, or before the reload: the page never loaded it.
    _push(live_control_plane)

    page.goto(live_kiosk_server.url)

    expect(page.locator("#runProtocolName")).to_have_text("examples/b")


def test_the_last_run_stays_named_until_another_is_loaded(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
    protocols_dir: Path,
) -> None:
    (protocols_dir / "a.pipette").write_text('gcode_print "hi"\n')
    page.goto(live_kiosk_server.url)
    _push(live_control_plane)
    _push(live_control_plane, status="error", message="Print job cancelled")

    page.reload()
    expect(page.locator("#runProtocolName")).to_have_text("examples/b")
    expect(page.locator("#statusMsg")).to_have_text("Print job cancelled")

    page.click('.tab-btn[data-page="protocols"]')
    page.click('.protocol-item[data-filename="a.pipette"]')
    page.click("#loadBtn")
    expect(page.locator("#runProtocolName")).to_have_text("a")


@pytest.fixture
def camera(live_control_plane: LiveControlPlane) -> None:
    """Answer every `server.webcams.list` with one enabled webcam."""
    client = live_control_plane.service.client
    assert isinstance(client, FakeWebSocketClient)
    send = client.send_jsonrpc

    def send_jsonrpc(payload: dict[str, Any], timeout: float = 5.0) -> dict[str, Any]:
        if payload.get("method") == "server.webcams.list":
            cam = {"name": "deck", "enabled": True, "stream_url": STREAM}
            return {"result": {"webcams": [cam]}}
        return send(payload, timeout)

    client.send_jsonrpc = send_jsonrpc  # type: ignore[method-assign]


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"paused": True, "message": "Paused: Out of tips: reload tb, then Resume"},
        {"paused": True, "message": LONG},
    ],
    ids=["running", "paused", "paused_long"],
)
def test_every_run_state_fits_800x480_with_the_camera(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
    camera: None,
    changes: dict[str, Any],
) -> None:
    page.set_viewport_size({"width": 800, "height": 480})
    page.goto(live_kiosk_server_with_moonraker.url)
    expect(page.locator("#cameraPanel")).to_be_visible()

    _push(live_control_plane, **changes)
    expect(page.locator("#statusMsg")).to_have_text(
        changes.get("message", "Running examples/b.pipette")
    )

    run_page = page.locator("#page-run")
    assert run_page.evaluate("el => el.scrollHeight <= el.clientHeight")
    bar = page.locator("#progressBar").bounding_box()
    assert bar is not None
    assert bar["height"] >= 16
    for button in ("#runBtn", "#cancelBtn"):
        box = page.locator(button).bounding_box()
        assert box is not None
        assert box["y"] + box["height"] <= 480
