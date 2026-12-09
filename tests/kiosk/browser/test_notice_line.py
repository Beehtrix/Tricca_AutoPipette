"""Real-browser coverage of the header notice line and the Cancel confirm.

The notice line under the header shows the result of the last header or
banner action (Home, the paused banner's Resume and Cancel; issues #270,
#271). A refusal shows in red until the next action or a tap; a success
clears after 6 s. Cancel, on the banner and the Run page, asks in the page
first: "Cancel run? Yes, cancel / Keep running", reverting after 5 s.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, Route, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.daemon.service import RunStatus

ERROR = re.compile(r"\berror\b")


def _fulfill(page: Page, path: str, status: int, body: str) -> None:
    def handle(route: Route) -> None:
        route.fulfill(status=status, content_type="application/json", body=body)

    page.route(path, handle)


def _push_paused(plane: LiveControlPlane) -> None:
    plane.service._current = RunStatus(
        status="running",
        message="Paused: press Resume to continue",
        run_id="r1",
        filename="a.pipette",
        paused=True,
        started=True,
    )
    plane.service._broadcast_status()


def test_a_refused_home_stays_in_red_until_tapped(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.clock.install()
    _fulfill(page, "**/home", 503, '{"detail": "Not connected to Moonraker"}')
    page.goto(live_kiosk_server.url)
    notice = page.locator("#noticeLine")

    page.click("#homeBtn")
    page.locator("header").get_by_role("button", name="Yes, home").click()

    expect(notice).to_have_text("Not connected to Moonraker")
    expect(notice).to_have_class(ERROR)
    page.clock.fast_forward(10_000)
    expect(notice).to_have_text("Not connected to Moonraker")
    notice.click()
    expect(notice).to_have_text("")


def test_a_home_that_starts_shows_the_message_then_clears(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.clock.install()
    _fulfill(page, "**/home", 200, '{"status": "done", "message": "init started"}')
    page.goto(live_kiosk_server.url)
    notice = page.locator("#noticeLine")

    page.click("#homeBtn")
    page.locator("header").get_by_role("button", name="Yes, home").click()

    expect(notice).to_have_text("init started")
    expect(notice).not_to_have_class(ERROR)
    page.clock.fast_forward(6_500)
    expect(notice).to_have_text("")


def test_a_refused_resume_shows_on_the_notice_line(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _fulfill(page, "**/run/resume", 409, '{"detail": "No paused run"}')
    page.goto(live_kiosk_server.url)
    _push_paused(live_control_plane)

    page.click("#pauseResumeBtn")

    expect(page.locator("#noticeLine")).to_have_text("No paused run")
    expect(page.locator("#noticeLine")).to_have_class(ERROR)


def test_banner_cancel_asks_in_the_page_first(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server.url)
    _push_paused(live_control_plane)
    banner = page.locator("#breakpointBanner")
    cancels: list[str] = []
    page.on(
        "request", lambda r: cancels.append(r.url) if "/run/cancel" in r.url else None
    )

    page.click("#pauseCancelBtn")
    expect(banner).to_contain_text("Cancel run?")
    banner.get_by_role("button", name="Keep running").click()
    expect(page.locator("#pauseCancelBtn")).to_be_visible()
    assert cancels == []

    page.click("#pauseCancelBtn")
    with page.expect_request("**/run/cancel"):
        banner.get_by_role("button", name="Yes, cancel").click()


def test_a_refused_banner_cancel_shows_on_the_notice_line(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _fulfill(page, "**/run/cancel", 503, '{"detail": "Control daemon not connected"}')
    page.goto(live_kiosk_server.url)
    _push_paused(live_control_plane)

    page.click("#pauseCancelBtn")
    page.locator("#breakpointBanner").get_by_role("button", name="Yes, cancel").click()

    expect(page.locator("#noticeLine")).to_have_text("Control daemon not connected")


def test_the_cancel_question_reverts_after_5_s(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.clock.install()
    page.goto(live_kiosk_server.url)
    _push_paused(live_control_plane)

    page.click("#cancelBtn")
    yes = page.locator("#page-run").get_by_role("button", name="Yes, cancel")
    expect(yes).to_be_visible()
    page.clock.fast_forward(5_500)
    expect(yes).to_have_count(0)
    expect(page.locator("#cancelBtn")).to_be_visible()
