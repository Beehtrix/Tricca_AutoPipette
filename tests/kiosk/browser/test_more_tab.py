"""Real-browser coverage of the More tab (issue #284).

The bench operator's pages (Protocols, Run, Tips, Move, Deck) are tabs;
Settings, Calibrate and Commands sit behind a More tab, which stays
highlighted while one of them is open.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect
from support.kiosk_nav import open_page
from support.live_kiosk_server import LiveKioskServer

ACTIVE = re.compile(r"\bactive\b")


def test_the_tab_bar_holds_the_daily_pages_and_more(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)

    expect(page.locator(".tab-btn")).to_have_text([
        "Protocols",
        "Run",
        "Tips",
        "Move",
        "Deck",
        "More",
    ])


def test_more_lists_the_expert_pages(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)

    page.click('.tab-btn[data-page="more"]')

    expect(page.locator("#page-more")).to_have_class(ACTIVE)
    expect(page.locator(".more-item .more-item-title")).to_have_text([
        "Settings",
        "Calibrate",
        "Commands",
    ])


def test_an_expert_page_opens_from_more_and_keeps_more_highlighted(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)

    open_page(page, "settings")

    expect(page.locator("#page-settings")).to_have_class(ACTIVE)
    expect(page.locator("#page-more")).not_to_have_class(ACTIVE)
    expect(page.locator('.tab-btn[data-page="more"]')).to_have_class(ACTIVE)
    # settings.js's onShow ran: the page rendered from GET /settings.
    expect(page.locator("#settingsGantry")).to_be_visible()


def test_tapping_more_again_returns_to_the_list(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)
    open_page(page, "commands")

    page.click('.tab-btn[data-page="more"]')

    expect(page.locator("#page-more")).to_have_class(ACTIVE)
    expect(page.locator("#page-commands")).not_to_have_class(ACTIVE)


def test_home_asks_first(page: Page, live_kiosk_server: LiveKioskServer) -> None:
    page.goto(live_kiosk_server.url)
    header = page.locator("header")
    homes: list[str] = []
    page.on("request", lambda r: homes.append(r.url) if "/home" in r.url else None)

    page.click("#homeBtn")
    expect(header).to_contain_text("Home all axes?")
    header.get_by_role("button", name="Not now").click()
    expect(page.locator("#homeBtn")).to_be_visible()
    assert homes == []

    page.click("#homeBtn")
    with page.expect_request("**/home"):
        header.get_by_role("button", name="Yes, home").click()
