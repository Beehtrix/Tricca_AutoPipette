"""Real-browser coverage of the header STOP and the Klipper fault banner.

STOP (issue #267) sits at the top right on every tab: one tap, no confirm,
always enabled unless the kiosk has lost tapd (`html.disconnected`, set by
the connection-loss work in #273), where it greys out with a small
"unavailable" under "STOP". While Klipper isn't ready a banner on every tab
says why, and offers Restart firmware after a shutdown (issue #272). While
Klipper is ready but x/y/z aren't homed (or a config change invalidated
homing) and no run is active, it asks for a Home. That comes from the pushed
status alone, so it survives a reload and shows on a fresh unhomed boot too.
While Klipper isn't ready, Home, Load/Run, Move,
Calibrate and Commands are greyed out; STOP stays live.
"""

from __future__ import annotations

import re
from typing import cast

import pytest

pytest.importorskip("playwright")

from fakes.fake_moonraker_state import FakeMoonrakerState
from fakes.fake_websocket_client import FakeWebSocketClient
from playwright.sync_api import Page, expect
from support.kiosk_nav import open_page
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.daemon.service import RunStatus

TABS = ["run", "protocols", "tips", "move", "deck", "settings", "calibrate", "commands"]


def _klippy(plane: LiveControlPlane, state: str | None, message: str = "") -> None:
    machine = cast("FakeMoonrakerState", plane.service.moonraker_state)
    # None stands in for a status with no Klipper state at all; the fake is
    # typed str, but the kiosk must handle a missing field too.
    machine.klippy_state, machine.klippy_message = cast("str", state), message
    plane.service._broadcast_status()


def _wait_live(page: Page) -> None:
    expect(page.locator("#connDot")).to_have_class(re.compile(r"\blive\b"))


def test_stop_is_on_every_tab_and_large(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.set_viewport_size({"width": 800, "height": 480})
    page.goto(live_kiosk_server.url)
    stop = page.locator("#stopBtn")
    for tab in TABS:
        open_page(page, tab)
        expect(stop).to_be_visible()
        expect(stop).to_be_enabled()
    box = stop.bounding_box()
    assert box is not None
    assert box["width"] >= 90
    assert box["height"] >= 90
    assert box["x"] + box["width"] >= 790  # far right


def test_one_tap_sends_the_stop_and_reports_it(
    page: Page, live_kiosk_server_with_moonraker: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server_with_moonraker.url)
    _wait_live(page)

    with page.expect_request("**/stop") as request:
        page.click("#stopBtn")

    assert request.value.method == "POST"
    expect(page.locator("#noticeLine")).to_have_text(re.compile(r"Emergency stop sent"))


def test_a_refused_stop_shows_in_red(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.route(
        "**/stop",
        lambda route: route.fulfill(
            status=503,
            content_type="application/json",
            body='{"detail": "Control daemon not connected"}',
        ),
    )
    page.goto(live_kiosk_server.url)

    page.click("#stopBtn")

    expect(page.locator("#noticeLine")).to_have_text("Control daemon not connected")
    expect(page.locator("#noticeLine")).to_have_class(re.compile(r"\berror\b"))


def test_stop_stays_enabled_while_running_and_while_klipper_is_down(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server.url)
    live_control_plane.service._current = RunStatus(
        status="running", filename="a.pipette", paused=True, started=True
    )
    live_control_plane.service._broadcast_status()
    expect(page.locator("#breakpointBanner")).to_be_visible()
    expect(page.locator("#stopBtn")).to_be_enabled()

    _klippy(live_control_plane, "shutdown", "Emergency stop")

    expect(page.locator("#faultBanner")).to_be_visible()
    expect(page.locator("#stopBtn")).to_be_enabled()


def test_stop_greys_out_when_the_kiosk_has_lost_tapd(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)
    stop = page.locator("#stopBtn")
    sub = stop.locator(".stop-sub")
    expect(sub).to_be_hidden()

    page.evaluate("document.documentElement.classList.add('disconnected')")

    # "STOP" stays the big label; "unavailable" is a small second line.
    expect(sub).to_be_visible()
    expect(sub).to_have_text("unavailable")
    expect(stop).to_be_disabled()
    sizes = page.evaluate(
        "[stopBtn, stopBtn.querySelector('.stop-sub')]"
        ".map(e => parseFloat(getComputedStyle(e).fontSize))"
    )
    assert sizes[1] < sizes[0]

    page.evaluate("document.documentElement.classList.remove('disconnected')")

    expect(sub).to_be_hidden()
    expect(stop).to_be_enabled()


def test_the_run_page_no_longer_says_cancel_is_not_a_stop(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)

    expect(page.locator("#page-run")).not_to_contain_text("emergency stop")


def test_shutdown_banner_offers_restart_firmware_on_every_tab(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server_with_moonraker.url)
    _klippy(live_control_plane, "shutdown", "Emergency stop: run FIRMWARE_RESTART")
    banner = page.locator("#faultBanner")

    for tab in TABS:
        open_page(page, tab)
        expect(banner).to_be_visible()
    expect(banner).to_contain_text("Klipper shutdown")
    expect(banner).to_contain_text("Emergency stop: run FIRMWARE_RESTART")

    with page.expect_request("**/firmware_restart"):
        banner.get_by_role("button", name="Restart firmware").click()
    expect(page.locator("#noticeLine")).to_have_text(
        re.compile(r"Firmware restart sent")
    )


def test_error_banner_asks_for_a_technician_without_a_button(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server.url)
    _klippy(live_control_plane, "error", "Option 'step_pin' in section 'stepper_x'")
    banner = page.locator("#faultBanner")

    expect(banner).to_contain_text("Option 'step_pin' in section 'stepper_x'")
    expect(banner).to_contain_text("Needs the Klipper config fixed: call a technician")
    expect(banner.get_by_role("button")).to_have_count(0)


# "unknown" or no state at all: Klipper not heard from yet (issue #303).
@pytest.mark.parametrize("state", ["startup", "disconnected", "unknown", None])
def test_startup_banner_waits_without_a_button(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
    state: str | None,
) -> None:
    page.goto(live_kiosk_server.url)
    _klippy(live_control_plane, state)
    banner = page.locator("#faultBanner")

    expect(banner).to_contain_text("Waiting for Klipper…")
    expect(banner.get_by_role("button")).to_have_count(0)
    expect(page.locator("#homeBtn")).to_be_disabled()


def test_the_run_card_says_stopped_with_the_reason(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server.url)
    _klippy(live_control_plane, "shutdown", "Emergency stop")

    expect(page.locator("#statusState")).to_have_text("Stopped")
    expect(page.locator("#statusMsg")).to_have_text("Emergency stop")


def test_controls_grey_out_while_klipper_is_not_ready(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server.url)
    _wait_live(page)
    open_page(page, "commands")
    page.fill("#commandInput", "vol_to_mm 10")
    expect(page.locator("#commandSendBtn")).to_be_enabled()

    _klippy(live_control_plane, "shutdown", "Emergency stop")

    expect(page.locator("#commandSendBtn")).to_be_disabled()
    expect(page.locator("#homeBtn")).to_be_disabled()
    expect(page.locator("#runBtn")).to_be_disabled()
    expect(page.locator("#loadBtn")).to_be_disabled()
    expect(page.locator("#calStartBtn")).to_be_disabled()
    for panel in page.locator(".move-panel").all():
        expect(panel).to_have_class(re.compile(r"\bdisabled\b"))
    expect(page.locator("#stopBtn")).to_be_enabled()

    _klippy(live_control_plane, "ready")

    expect(page.locator("#commandSendBtn")).to_be_enabled()
    expect(page.locator("#homeBtn")).to_be_enabled()


def _toolhead(plane: LiveControlPlane, axes: str) -> None:
    client = cast("FakeWebSocketClient", plane.service.client)
    client.trigger_notification(
        "notify_status_update",
        [{"toolhead": {"position": [0, 0, 0, 0], "homed_axes": axes}}, 1.0],
    )


def _run(plane: LiveControlPlane, status: str) -> None:
    plane.service._current = RunStatus(
        status=status,  # type: ignore[arg-type]
        filename="a.pipette",
        started=True,
    )
    plane.service._broadcast_status()


def test_after_a_restart_the_banner_asks_for_a_home_until_one_completes(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server_with_moonraker.url)
    _wait_live(page)
    banner = page.locator("#faultBanner")
    _toolhead(live_control_plane, "xyz")
    expect(banner).to_be_hidden()

    _klippy(live_control_plane, "shutdown", "Emergency stop")
    expect(banner).to_contain_text("Klipper shutdown")
    _toolhead(live_control_plane, "")
    _klippy(live_control_plane, "ready")

    expect(banner).to_contain_text("Home required")
    banner.get_by_role("button", name="Home").click()
    expect(banner).to_contain_text("Home all axes?")
    with page.expect_request("**/home"):
        banner.get_by_role("button", name="Yes, home").click()

    _toolhead(live_control_plane, "xyz")
    expect(banner).to_be_hidden()


def test_home_required_survives_a_reload(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server_with_moonraker.url)
    _wait_live(page)
    _klippy(live_control_plane, "shutdown", "Emergency stop")
    _toolhead(live_control_plane, "")
    _klippy(live_control_plane, "ready")
    expect(page.locator("#faultBanner")).to_contain_text("Home required")

    page.reload()

    expect(page.locator("#faultBanner")).to_contain_text("Home required")


def test_a_fresh_unhomed_boot_asks_for_a_home(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _toolhead(live_control_plane, "")
    _klippy(live_control_plane, "ready")  # tapd's push as Klipper comes up
    page.goto(live_kiosk_server_with_moonraker.url)

    expect(page.locator("#faultBanner")).to_contain_text("Home required")
    expect(page.locator("#faultHomeBtn")).to_be_visible()


def test_invalidated_homing_asks_for_a_home(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server_with_moonraker.url)
    _wait_live(page)
    _toolhead(live_control_plane, "xyz")
    banner = page.locator("#faultBanner")
    expect(banner).to_be_hidden()

    live_control_plane.service._homing_invalidated = True
    live_control_plane.service._broadcast_status()

    expect(banner).to_contain_text("Home required")


def test_home_required_is_not_shown_during_a_run(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server_with_moonraker.url)
    _wait_live(page)
    _toolhead(live_control_plane, "")
    _klippy(live_control_plane, "ready")
    expect(page.locator("#faultBanner")).to_contain_text("Home required")

    _run(live_control_plane, "running")

    expect(page.locator("#faultBanner")).to_be_hidden()


@pytest.mark.parametrize(
    ("tab", "banner"), [("calibrate", "#calLockBanner"), ("commands", "#commandLock")]
)
def test_lock_banners_name_the_reason(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
    tab: str,
    banner: str,
) -> None:
    page.goto(live_kiosk_server.url)
    _wait_live(page)
    open_page(page, tab)
    lock = page.locator(banner)

    _klippy(live_control_plane, "shutdown", "Emergency stop")
    expect(lock).to_be_visible()
    expect(lock).to_contain_text("Locked until Klipper is ready.")

    _run(live_control_plane, "running")
    expect(lock).to_contain_text("Locked while a protocol is running.")

    _run(live_control_plane, "done")
    _klippy(live_control_plane, "ready")
    expect(lock).to_be_hidden()
