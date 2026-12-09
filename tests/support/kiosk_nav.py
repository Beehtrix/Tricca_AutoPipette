"""Open a kiosk page the way an operator does (issue #284).

Run, Protocols, Tips, Move and Deck are tabs; Settings, Calibrate and
Commands sit behind the More tab.
"""

from __future__ import annotations

from playwright.sync_api import Page

MORE_PAGES = ("settings", "calibrate", "commands")


def open_page(page: Page, name: str) -> None:
    """Tap the tab for `name`, through More for the expert pages."""
    if name in MORE_PAGES:
        page.click('.tab-btn[data-page="more"]')
        page.click(f'.more-item[data-page="{name}"]')
    else:
        page.click(f'.tab-btn[data-page="{name}"]')
