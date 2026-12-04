"""Real-browser coverage of the Move page's sub-views (issue #282).

Move is three sub-views behind a segmented switch, Jog, Go to and
Location, each one screen with its feedback line under its controls. The
tab always opens at the top, on Jog, and the jog buttons look disabled
while the machine isn't homed.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright")

from fakes.fake_moonraker_state import FakeMoonrakerState
from fakes.fake_websocket_client import FakeWebSocketClient
from playwright.sync_api import Page, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.daemon.moonraker_state import AxisConfig, PlateAxis

ACTIVE = re.compile(r"\bactive\b")


def _open_move(page: Page, server: LiveKioskServer) -> None:
    page.goto(server.url)
    page.click('.tab-btn[data-page="move"]')


def _push_homed(plane: LiveControlPlane) -> None:
    assert isinstance(plane.service.client, FakeWebSocketClient)
    plane.service.client.trigger_notification(
        "notify_status_update",
        [{"toolhead": {"position": [1.0, 2.0, 0.0, 0.0], "homed_axes": "xyz"}}, 1.0],
    )


def test_opens_on_jog_with_the_other_views_hidden(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    _open_move(page, live_kiosk_server)

    expect(page.locator('.move-view-btn[data-view="jog"]')).to_have_class(ACTIVE)
    expect(page.locator("#movePanelJog")).to_be_visible()
    expect(page.locator("#movePanelAbs")).to_be_hidden()
    expect(page.locator("#movePanelLoc")).to_be_hidden()


@pytest.mark.parametrize(
    ("view", "panel"), [("goto", "#movePanelAbs"), ("loc", "#movePanelLoc")]
)
def test_the_switch_shows_one_view_at_a_time(
    page: Page, live_kiosk_server: LiveKioskServer, view: str, panel: str
) -> None:
    _open_move(page, live_kiosk_server)

    page.click(f'.move-view-btn[data-view="{view}"]')

    expect(page.locator(f'.move-view-btn[data-view="{view}"]')).to_have_class(ACTIVE)
    expect(page.locator('.move-view-btn[data-view="jog"]')).not_to_have_class(ACTIVE)
    expect(page.locator(panel)).to_be_visible()
    expect(page.locator("#movePanelJog")).to_be_hidden()


def test_returning_to_the_tab_reopens_jog_at_the_top(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.set_viewport_size({"width": 800, "height": 300})
    _open_move(page, live_kiosk_server)
    page.click('.move-view-btn[data-view="goto"]')
    page.locator("#page-move").evaluate("el => { el.scrollTop = el.scrollHeight; }")

    page.click('.tab-btn[data-page="run"]')
    page.click('.tab-btn[data-page="move"]')

    expect(page.locator("#movePanelJog")).to_be_visible()
    assert page.locator("#page-move").evaluate("el => el.scrollTop") == 0


def test_jog_buttons_look_disabled_until_homed(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _open_move(page, live_kiosk_server_with_moonraker)
    jog = page.locator("#movePanelJog .dpad-btn")
    expect(jog.first).to_be_disabled()

    _push_homed(live_control_plane)

    for i in range(jog.count()):
        expect(jog.nth(i)).to_be_enabled()


@pytest.mark.parametrize("plates", [0, 6])
def test_jog_controls_and_feedback_fit_the_touch_screen(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
    plates: int,
) -> None:
    # The 5" kiosk is 800x480; with the machine homed, the jog feedback line
    # must be on screen without scrolling (it was at y = 600), with no
    # plates or with nick's six.
    fake = live_control_plane.service.moonraker_state
    assert isinstance(fake, FakeMoonrakerState)
    fake.axis_config = AxisConfig(  # type: ignore[misc]
        plates=tuple(
            PlateAxis(f"plate{i + 1}", "UVWABC"[i], 0.0, 407.0, (0.0,))
            for i in range(plates)
        ),
        z_safe=0.0,
        park_tol=0.1,
    )
    page.set_viewport_size({"width": 800, "height": 480})
    _open_move(page, live_kiosk_server_with_moonraker)
    _push_homed(live_control_plane)
    expect(page.locator("#moveNotHomedBanner")).not_to_have_class(ACTIVE)
    if plates:
        expect(page.locator("#movePlateCol")).to_be_visible()
    page.evaluate("document.getElementById('moveJogFeedback').textContent = 'Moving…'")

    page_box = page.locator("#page-move").bounding_box()
    feedback = page.locator("#moveJogFeedback").bounding_box()
    assert page_box is not None and feedback is not None
    assert feedback["y"] + feedback["height"] <= page_box["y"] + page_box["height"]
