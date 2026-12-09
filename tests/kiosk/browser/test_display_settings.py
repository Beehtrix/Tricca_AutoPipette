"""Real-browser coverage of the shared visual system (issue #293).

Light is the default theme (nick's panel glare and blue shift, #295); the
Dark/Light and Desktop/Touch switches live in Settings → Display and are
remembered per panel. The bundled font loads from the kiosk itself, and the
shared components meet the agreed sizes on the touch layout: 7 mm (52 px on
nick's panel) for any control, 9 mm (67 px) for primary actions, 16 px body
text.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect
from support.kiosk_nav import open_page
from support.live_kiosk_server import LiveKioskServer

DARK = re.compile(r"\btheme-dark\b")
DESKTOP = re.compile(r"\bdesktop-mode\b")

CONTROL_PX = 52
PRIMARY_PX = 67


def _open_settings(page: Page) -> None:
    open_page(page, "settings")
    page.click("#settingsDisplay summary")  # closed by default (#287)


def _luminance(page: Page, selector: str) -> float:
    return page.eval_on_selector(
        selector,
        """el => {
          const [r, g, b] = getComputedStyle(el).backgroundColor
            .match(/\\d+/g).map(Number);
          return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
        }""",
    )


def test_light_is_the_default_and_dark_is_remembered(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)
    html = page.locator("html")
    expect(html).not_to_have_class(DARK)
    assert _luminance(page, "body") > 0.8

    _open_settings(page)
    page.click("#themeToggleBtn")
    expect(html).to_have_class(DARK)
    assert _luminance(page, "body") < 0.2

    page.reload()
    expect(html).to_have_class(DARK)


def test_layout_switch_moved_from_the_header_to_settings(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)
    expect(page.locator("header #layoutToggleBtn")).to_have_count(0)
    _open_settings(page)
    expect(page.locator("#page-settings #layoutToggleBtn")).to_be_visible()


def test_bundled_font_and_logo_are_used(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.goto(live_kiosk_server.url)
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.fonts.check('16px \"Atkinson Hyperlegible\"')")
    family = page.eval_on_selector("body", "el => getComputedStyle(el).fontFamily")
    assert family.startswith('"Atkinson Hyperlegible"')
    loaded = page.evaluate(
        "[...document.fonts].filter(f => f.status === 'loaded')"
        ".map(f => f.family.replace(/\"/g, ''))"
    )
    assert "Atkinson Hyperlegible" in loaded
    expect(page.locator("header img.logo-mark")).to_have_attribute(
        "src", "/static/tricca-logo.png"
    )


def _heights(page: Page, selector: str) -> list[tuple[str, float]]:
    return page.eval_on_selector_all(
        selector,
        """els => els
          .filter(el => el.getClientRects().length)
          .map(el => [el.id || el.className || el.tagName,
                      el.getBoundingClientRect().height])""",
    )


@pytest.mark.parametrize("tab", ["run", "move", "settings", "calibrate"])
def test_shared_components_meet_the_touch_sizes(
    page: Page, live_kiosk_server: LiveKioskServer, tab: str
) -> None:
    page.set_viewport_size({"width": 800, "height": 480})
    page.goto(live_kiosk_server.url)
    open_page(page, tab)
    page.wait_for_timeout(300)

    small = [
        h for h in _heights(page, ".btn, .input, .tab-btn") if h[1] < CONTROL_PX - 0.5
    ]
    assert small == []
    small_primary = [h for h in _heights(page, ".btn-lg") if h[1] < PRIMARY_PX - 0.5]
    assert small_primary == []
    body = page.eval_on_selector("body", "el => getComputedStyle(el).fontSize")
    assert body == "16px"


def test_primary_actions_are_large(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    page.set_viewport_size({"width": 800, "height": 480})
    page.goto(live_kiosk_server.url)
    for selector in ("#homeBtn", "#runBtn", "#stopBtn", "#pauseResumeBtn"):
        assert page.eval_on_selector(
            selector, "el => el.classList.contains('btn-lg') || el.id === 'stopBtn'"
        ), selector
    expect(page.locator("#homeBtn")).to_be_visible()
    assert (
        page.eval_on_selector("#homeBtn", "el => el.getBoundingClientRect().height")
        >= PRIMARY_PX - 0.5
    )
    page.click('.tab-btn[data-page="move"]')
    for view, selector in (("goto", "#moveAbsGoBtn"), ("loc", "#moveLocGoBtn")):
        page.click(f'.move-view-btn[data-view="{view}"]')  # issue #282
        assert (
            page.eval_on_selector(selector, "el => el.getBoundingClientRect().height")
            >= PRIMARY_PX - 0.5
        ), selector
