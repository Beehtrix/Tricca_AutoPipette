"""Real-browser coverage of the lost-connection banner in `app.js` (#273).

Two links can drop: the browser's `/ws/status` socket to the kiosk backend
("kiosk service"), and the backend's own link to `tapd` ("control
daemon", `tapd_connected`). Either one disables every control at once,
greys the page as "Last known", and shows the banner about 2 s later.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, WebSocketRoute, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

ACTIVE = re.compile(r"\bactive\b")
LONG = re.compile(r"\blong\b")
DISCONNECTED = re.compile(r"\bdisconnected\b")


def test_losing_tapd_disables_controls_and_names_the_link(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server.url)
    expect(page.locator("#homeBtn")).to_be_enabled()

    live_control_plane.stop()

    expect(page.locator("html")).to_have_class(DISCONNECTED)
    expect(page.locator("#homeBtn")).to_be_disabled()
    expect(page.locator("#page-run > *").first).to_have_attribute("inert", "")
    expect(page.locator("#lastKnown")).to_be_visible()
    expect(page.locator("#connLostBanner")).to_have_class(ACTIVE)
    expect(page.locator("#connLostBanner")).to_contain_text(
        "Lost connection to the machine: reconnecting…"
    )
    expect(page.locator("#connLostLink")).to_have_text("control daemon")


def test_the_banner_waits_2_s_and_the_power_hint_60_s(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.clock.install()
    page.goto(live_kiosk_server.url)
    expect(page.locator("#homeBtn")).to_be_enabled()

    live_control_plane.stop()
    expect(page.locator("#homeBtn")).to_be_disabled()  # at once, no grace
    banner = page.locator("#connLostBanner")
    page.clock.run_for(1000)
    expect(banner).not_to_have_class(ACTIVE)
    page.clock.run_for(1500)
    expect(banner).to_have_class(ACTIVE)
    expect(page.locator("#connLostHint")).to_be_hidden()

    page.clock.run_for(60_000)
    expect(banner).to_have_class(LONG)
    expect(page.locator("#connLostHint")).to_have_text(
        "If this doesn't clear, power the machine off and on."
    )


def test_a_kiosk_reconnect_clears_the_banner_and_refetches_the_tab(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    sockets: list[WebSocketRoute] = []

    def proxy(ws: WebSocketRoute) -> None:
        ws.connect_to_server()
        sockets.append(ws)

    page.route_web_socket("**/ws/status", proxy)
    page.goto(live_kiosk_server.url)
    page.click(".tab-btn[data-page='tips']")
    expect(page.locator("#homeBtn")).to_be_enabled()

    with page.expect_request("**/tips"):
        sockets[-1].close()
        expect(page.locator("#connLostLink")).to_have_text("kiosk service")
        expect(page.locator("#homeBtn")).to_be_disabled()
        # app.js retries every 2 s; the proxy lets the retry through.
        expect(page.locator("html")).not_to_have_class(DISCONNECTED)

    expect(page.locator("#connLostBanner")).not_to_have_class(ACTIVE)
    expect(page.locator("#lastKnown")).to_be_hidden()
    expect(page.locator("#homeBtn")).to_be_enabled()
