"""Daemon-supplied names render as text, never as HTML (issue #291)."""

from __future__ import annotations

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect
from support.kiosk_nav import open_page
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.core.coordinate import Coordinate

NAME = '"><img src=x onerror="window.pwned=1"><b>x</b>'


@pytest.mark.parametrize(
    ("tab", "select"),
    [
        ("move", "#moveLocSelect"),
        ("calibrate", "#calSourceSelect"),
        ("calibrate", "#calDestSelect"),
    ],
)
def test_location_name_in_a_dropdown_is_literal_text(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
    tab: str,
    select: str,
) -> None:
    lm = live_control_plane.service._autopipette.location_manager
    lm.set_coordinate(NAME, Coordinate(x=1.0, y=2.0, z=3.0))
    page.goto(live_kiosk_server.url)
    open_page(page, tab)

    options = page.locator(f"{select} option")
    expect(options).to_have_count(2)
    expect(options.nth(1)).to_have_text(NAME)
    assert options.nth(1).get_attribute("value") == NAME
    assert page.locator(f"{select} img, {select} b").count() == 0
    assert page.evaluate("window.pwned") is None
