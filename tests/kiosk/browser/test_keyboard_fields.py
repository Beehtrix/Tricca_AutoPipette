"""A focused field stays above the on-screen keyboard (issue #289).

The rig's onboard keyboard docks over the bottom 190 px of the 800x480 panel
without resizing the page. While a text field has focus the page adds that
much bottom space and scrolls the field to just above the keyboard; the
space goes again once focus leaves the fields.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, ViewportSize, expect
from support.kiosk_nav import open_page
from support.live_kiosk_server import LiveKioskServer

OSK_PX = 190
OPEN = re.compile(r"\bkeyboard-open\b")
PANEL: ViewportSize = {"width": 800, "height": 480}


def _bottom(page: Page, selector: str) -> float:
    return page.eval_on_selector(selector, "el => el.getBoundingClientRect().bottom")


def test_the_last_settings_field_scrolls_above_the_keyboard(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.set_viewport_size(PANEL)
    page.goto(live_kiosk_server.url)
    open_page(page, "settings")
    last = ".settings-liquid input >> nth=-1"
    expect(page.locator(last)).to_be_attached()

    page.locator(last).focus()

    expect(page.locator("html")).to_have_class(OPEN)
    bottom = _bottom(page, last)
    assert 0 < bottom <= PANEL["height"] - OSK_PX


def test_the_space_goes_when_focus_leaves_the_fields(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.set_viewport_size(PANEL)
    page.goto(live_kiosk_server.url)
    open_page(page, "commands")
    page.locator("#commandInput").focus()
    expect(page.locator("html")).to_have_class(OPEN)
    padded = page.eval_on_selector(
        "#page-commands", "el => parseFloat(getComputedStyle(el).paddingBottom)"
    )
    assert padded >= OSK_PX

    page.locator("#commandInput").blur()

    expect(page.locator("html")).not_to_have_class(OPEN)


def test_moving_between_fields_keeps_the_space(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.set_viewport_size(PANEL)
    page.goto(live_kiosk_server.url)
    page.click('.tab-btn[data-page="move"]')
    page.click('.move-view-btn[data-view="goto"]')
    page.locator("#moveXInput").focus()
    page.locator("#moveZInput").focus()

    expect(page.locator("html")).to_have_class(OPEN)
    assert _bottom(page, "#moveZInput") <= PANEL["height"] - OSK_PX


def test_checkboxes_do_not_open_the_keyboard(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)
    page.locator("#developerModeSwitch").focus()
    expect(page.locator("html")).not_to_have_class(OPEN)
