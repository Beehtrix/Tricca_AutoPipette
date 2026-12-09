"""Real-browser coverage of the Tips page layout and locks (issues #280, #281).

One box at a time behind a row of box tabs, cells as real buttons sized up
toward 52 px with no sideways scroll at 800x480, a readable lock during a
run, a two-step confirm on Reloaded, and refusals shown on the box's card.
"""

from __future__ import annotations

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.core.coordinate import Coordinate
from tricca_autopipette.core.plates import PlateParams
from tricca_autopipette.core.well import StrategyType, Well
from tricca_autopipette.daemon.service import RunStatus

REFUSED = '{"ok": false, "message": "refused for a reason", "data": null}'


def _add_big_boxes(plane: LiveControlPlane) -> None:
    """Add two 96-tip boxes, the size that used to overflow 800 px."""
    locations = plane.service._autopipette.location_manager
    for name, y in (("box_a", 60.0), ("box_b", 200.0)):
        well = Well(
            coor=Coordinate(x=120.0, y=y, z=20.0),
            dip_top=5.0,
            strategy_type=StrategyType.SIMPLE,
        )
        locations.set_plate(
            name,
            PlateParams(
                plate_type="tipbox",
                well_template=well,
                num_row=8,
                num_col=12,
                spacing_row=9.0,
                spacing_col=9.0,
            ),
        )
    locations.tipbox_manager.set_consumed("box_a", set(range(30)))


def _open_tips(page: Page, server: LiveKioskServer) -> None:
    page.set_viewport_size({"width": 800, "height": 480})
    page.goto(server.url)
    page.click('.tab-btn[data-page="tips"]')


def test_one_box_at_a_time_behind_tabs_with_tips_left(
    page: Page,
    live_kiosk_server_with_plates: LiveKioskServer,
    live_control_plane_with_plates: LiveControlPlane,
) -> None:
    _add_big_boxes(live_control_plane_with_plates)
    _open_tips(page, live_kiosk_server_with_plates)

    tabs = page.locator(".tipbox-tab")
    expect(tabs).to_have_count(3)
    expect(tabs.nth(1)).to_contain_text("box_a")
    expect(tabs.nth(1)).to_contain_text("66 left")
    expect(page.locator(".tipbox-card")).to_have_count(1)
    expect(page.locator('.tipbox-card[data-box="tipbox"]')).to_be_visible()

    tabs.nth(1).click()

    expect(page.locator(".tipbox-card")).to_have_count(1)
    expect(page.locator('.tipbox-card[data-box="box_a"]')).to_be_visible()


def test_a_96_tip_box_fits_800_wide_with_bigger_cells(
    page: Page,
    live_kiosk_server_with_plates: LiveKioskServer,
    live_control_plane_with_plates: LiveControlPlane,
) -> None:
    _add_big_boxes(live_control_plane_with_plates)
    _open_tips(page, live_kiosk_server_with_plates)
    page.locator(".tipbox-tab", has_text="box_b").click()
    cell = page.get_by_role("button", name="H12 available")
    expect(cell).to_be_visible()

    overflow = page.evaluate(
        "() => [...document.querySelectorAll('#page-tips, #page-tips *')]"
        ".some(e => e.scrollWidth > e.clientWidth + 1"
        " && getComputedStyle(e).overflowX !== 'visible')"
        " || document.documentElement.scrollWidth > 800"
    )
    assert not overflow
    box = cell.bounding_box()
    assert box is not None
    assert box["x"] + box["width"] <= 800
    assert box["width"] >= 40


def test_cells_are_buttons_named_by_well_and_state(
    page: Page,
    live_kiosk_server_with_plates: LiveKioskServer,
    live_control_plane_with_plates: LiveControlPlane,
) -> None:
    manager = live_control_plane_with_plates.service._autopipette.location_manager
    manager.tipbox_manager.return_tip("tipbox", 0)
    _open_tips(page, live_kiosk_server_with_plates)

    used = page.get_by_role("button", name="A1 used")
    expect(used).to_have_text("u")
    expect(page.get_by_role("button", name="A2 available")).to_be_visible()

    page.get_by_role("button", name="A2 available").click()

    expect(page.get_by_role("button", name="A2 empty")).to_be_visible()


def test_reloaded_asks_first_then_resets(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    _open_tips(page, live_kiosk_server_with_plates)
    page.get_by_role("button", name="A1 available").click()
    expect(page.get_by_role("button", name="A1 empty")).to_be_visible()

    page.click(".tipbox-reset-btn")
    expect(page.locator(".confirm-question")).to_have_text("Mark tipbox full?")
    page.get_by_role("button", name="Yes", exact=True).click()

    expect(page.get_by_role("button", name="A1 available")).to_be_visible()


def test_cancel_on_reloaded_leaves_the_box_alone(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    _open_tips(page, live_kiosk_server_with_plates)
    page.get_by_role("button", name="A1 available").click()
    expect(page.get_by_role("button", name="A1 empty")).to_be_visible()

    page.click(".tipbox-reset-btn")
    page.get_by_role("button", name="Cancel", exact=True).click()

    expect(page.locator(".tipbox-reset-btn")).to_be_visible()
    expect(page.get_by_role("button", name="A1 empty")).to_be_visible()


@pytest.mark.parametrize("route", ["**/tips/reset", "**/tips/set"])
def test_a_refusal_shows_its_reason_on_the_card(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer, route: str
) -> None:
    page.route(
        route,
        lambda r: r.fulfill(status=200, content_type="application/json", body=REFUSED),
    )
    _open_tips(page, live_kiosk_server_with_plates)

    if route.endswith("reset"):
        page.click(".tipbox-reset-btn")
        page.get_by_role("button", name="Yes", exact=True).click()
    else:
        page.get_by_role("button", name="A1 available").click()

    card = page.locator('.tipbox-card[data-box="tipbox"]')
    expect(card.locator(".tipbox-error")).to_have_text("refused for a reason")


def test_during_a_run_the_page_is_locked_but_readable(
    page: Page,
    live_kiosk_server_with_plates: LiveKioskServer,
    live_control_plane_with_plates: LiveControlPlane,
) -> None:
    _open_tips(page, live_kiosk_server_with_plates)
    expect(page.get_by_role("button", name="A1 available")).to_be_enabled()

    service = live_control_plane_with_plates.service
    service._current = RunStatus(status="running", run_id="r1", filename="a.pipette")
    service._broadcast_status()

    expect(page.locator("#tipsLockNote")).to_be_visible()
    expect(page.locator("#tipsLockNote")).to_contain_text("protocol is running")
    expect(page.get_by_role("button", name="A1 available")).to_be_disabled()
    expect(page.locator(".tipbox-reset-btn")).to_be_disabled()
    opacity = page.locator(".tipbox-card").evaluate("e => getComputedStyle(e).opacity")
    assert opacity == "1"
