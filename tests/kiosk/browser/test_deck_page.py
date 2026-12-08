"""Real-browser coverage of `deck.js`: the Deck page's spatial tiles and
tap interactions (issue #87).

Drives the real rendered page against `live_kiosk_server_with_plates`'s
tipbox ("tipbox", 1x2, both positions present by default -- see
`tests/conftest.py`'s `_add_tipbox_waste_and_plate`), waste container
("waste"), and 4-well plate ("plate_a"), the same fixture
`test_tips_toggle.py`/`test_tab_switching.py` already use.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, ViewportSize, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.core.coordinate import Coordinate
from tricca_autopipette.core.pipette_models import DeckGrid

ACTIVE = re.compile(r"\bactive\b")
SELECTED = re.compile(r"\bselected\b")


def _goto_deck(page: Page, server: LiveKioskServer) -> None:
    page.goto(server.url)
    page.click('.tab-btn[data-page="deck"]')


KIOSK: ViewportSize = {"width": 800, "height": 480}


def test_no_locations_shows_a_plain_message_and_no_map(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    # "Nothing configured" must read as such, not as an empty map (#286).
    _goto_deck(page, live_kiosk_server)

    expect(page.locator("#deckEmpty")).to_contain_text("No locations defined")
    expect(page.locator("#deckSquare")).to_be_hidden()
    expect(page.locator("#deckInfo")).to_be_hidden()


def test_no_decorative_grid_is_drawn_without_a_deck_grid(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    _goto_deck(page, live_kiosk_server_with_plates)

    expect(page.locator("#deckSquare")).to_be_visible()
    expect(page.locator(".deck-schematic")).to_have_count(0)


def test_every_location_is_a_labelled_button(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    # The name is on the tile, not in a tooltip (#286).
    _goto_deck(page, live_kiosk_server_with_plates)

    for name in ("tipbox", "waste", "plate_a"):
        tile = page.locator(f'button.deck-tile[data-name="{name}"]')
        expect(tile).to_be_visible()
        expect(tile.locator(".deck-tile-name")).to_have_text(name)
        expect(tile).to_have_accessible_name(re.compile(name))


def test_a_tile_is_positioned_from_its_real_mm_coordinates(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    # tipbox sits at x=10, y=10 (tests/conftest.py). toPercent's formula
    # (deck.js): left = 100 - x/400*100, top = y/400*100.
    _goto_deck(page, live_kiosk_server_with_plates)

    tile = page.locator('.deck-tile[data-name="tipbox"]')
    assert tile.evaluate("el => el.style.getPropertyValue('--left')") == "97.5%"
    assert tile.evaluate("el => el.style.getPropertyValue('--top')") == "2.5%"


def test_tiles_stay_inside_the_deck_square(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    # tipbox at x=10 is near the right edge: its tile is clamped inside.
    page.set_viewport_size(KIOSK)
    _goto_deck(page, live_kiosk_server_with_plates)

    square = page.locator("#deckSquare").bounding_box()
    assert square is not None
    for name in ("tipbox", "waste", "plate_a"):
        box = page.locator(f'.deck-tile[data-name="{name}"]').bounding_box()
        assert box is not None
        assert box["x"] >= square["x"] - 1
        assert box["x"] + box["width"] <= square["x"] + square["width"] + 1
        assert box["y"] >= square["y"] - 1


def test_a_tipbox_tile_says_how_many_tips_are_left(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    _goto_deck(page, live_kiosk_server_with_plates)

    expect(page.locator('.deck-tile[data-name="tipbox"]')).to_contain_text(
        "2 of 2 tips"
    )
    expect(page.locator('.deck-tile[data-name="waste"]')).not_to_contain_text("tips")


def test_tapping_a_tile_shows_its_details_in_the_right_half(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    page.set_viewport_size(KIOSK)
    _goto_deck(page, live_kiosk_server_with_plates)

    page.click('.deck-tile[data-name="waste"]')

    info = page.locator("#deckInfo")
    expect(info).to_contain_text("waste")
    expect(info).to_contain_text("WasteContainer")
    expect(info).to_contain_text("50")
    box = info.bounding_box()
    assert box is not None
    assert box["x"] >= 380
    assert box["y"] + 40 <= 480  # starts on screen, not below the fold


def test_tapping_a_tile_marks_it_selected(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    _goto_deck(page, live_kiosk_server_with_plates)

    page.click('.deck-tile[data-name="waste"]')

    expect(page.locator('.deck-tile[data-name="waste"]')).to_have_class(SELECTED)
    expect(page.locator('.deck-tile[data-name="waste"]')).to_have_attribute(
        "aria-pressed", "true"
    )
    # Selection is exclusive -- only the tapped tile carries it.
    expect(page.locator('.deck-tile[data-name="tipbox"]')).not_to_have_class(SELECTED)


def test_tapping_a_tipbox_shows_details_and_edit_tips_opens_tips(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    _goto_deck(page, live_kiosk_server_with_plates)

    page.click('.deck-tile[data-name="tipbox"]')

    expect(page.locator("#page-deck")).to_have_class(ACTIVE)
    expect(page.locator("#deckInfo")).to_contain_text("tipbox")
    page.get_by_role("button", name="Edit tips").click()
    expect(page.locator("#page-tips")).to_have_class(ACTIVE)
    expect(page.locator('.tipbox-card[data-box="tipbox"]')).to_be_visible()


def test_non_tipbox_details_have_no_tip_grid_or_edit_button(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    _goto_deck(page, live_kiosk_server_with_plates)

    page.click('.deck-tile[data-name="waste"]')

    expect(page.locator("#deckInfo .deck-mini-grid")).to_have_count(0)
    expect(page.get_by_role("button", name="Edit tips")).to_have_count(0)


def test_tipbox_details_draw_a_visible_tip_grid(
    page: Page, live_kiosk_server_with_plates: LiveKioskServer
) -> None:
    # The cells used to measure 0x0 (#286).
    _goto_deck(page, live_kiosk_server_with_plates)

    page.click('.deck-tile[data-name="tipbox"]')

    cells = page.locator("#deckInfo .deck-mini-cell.present")
    expect(cells).to_have_count(2)
    box = cells.first.bounding_box()
    assert box is not None
    assert box["width"] >= 12
    assert box["height"] >= 12


def test_tip_states_read_without_colour_and_never_red(
    page: Page,
    live_kiosk_server_with_plates: LiveKioskServer,
    live_control_plane_with_plates: LiveControlPlane,
) -> None:
    # As on Tips (#290): used is a "u", empty an outline, neither red.
    manager = live_control_plane_with_plates.service._autopipette.location_manager
    manager.tipbox_manager.return_tip("tipbox", 0)
    manager.tipbox_manager.set_consumed("tipbox", {0, 1})
    _goto_deck(page, live_kiosk_server_with_plates)

    page.click('.deck-tile[data-name="tipbox"]')

    used = page.locator("#deckInfo .deck-mini-cell.used")
    empty = page.locator("#deckInfo .deck-mini-cell.empty")
    expect(used).to_have_text("u")
    expect(empty).to_have_text("")
    for cell in (used, empty):
        colours = cell.evaluate(
            "el => { const s = getComputedStyle(el);"
            " return [s.backgroundColor, s.borderTopColor, s.color]; }"
        )
        for colour in colours:
            r, g, b = (int(v) for v in re.findall(r"\d+", colour)[:3])
            assert not (r > 180 and g < 100 and b < 100), colour


def test_a_rig_with_a_deck_grid_gets_slots_drawn_the_way_the_map_is(
    page: Page,
    live_kiosk_server_with_plates: LiveKioskServer,
    live_control_plane_with_plates: LiveControlPlane,
) -> None:
    # tipbox (10, 10), waste (50, 50), plate_a (100, 100). X0 is the right
    # edge and Y0 the top, so high X is the left column, low Y the top row.
    system = live_control_plane_with_plates.service._autopipette.system_config
    system.deck_grid = DeckGrid(x_edges=[75], y_edges=[30])
    _goto_deck(page, live_kiosk_server_with_plates)

    expect(page.locator(".deck-slot")).to_have_count(4)
    expect(page.locator('.deck-slot[data-slot="0,1"]')).to_contain_text("tipbox")
    expect(page.locator('.deck-slot[data-slot="1,1"]')).to_contain_text("waste")
    expect(page.locator('.deck-slot[data-slot="1,0"]')).to_contain_text("plate_a")
    expect(page.locator('.deck-slot[data-slot="0,0"] .deck-slot-empty')).to_be_visible()
    expect(page.locator("#deckSquare")).to_be_hidden()

    expect(
        page.locator('button.deck-slot-content[data-name="tipbox"]')
    ).to_contain_text("2 of 2 tips")
    page.click('.deck-slot-content[data-name="tipbox"]')
    expect(page.locator("#deckInfo")).to_contain_text("Edit tips")


def test_location_details_are_rendered_as_text(
    page: Page,
    live_kiosk_server_with_plates: LiveKioskServer,
    live_control_plane_with_plates: LiveControlPlane,
) -> None:
    manager = live_control_plane_with_plates.service._autopipette.location_manager
    manager.set_coordinate("<b>spot</b>", Coordinate(x=200.0, y=200.0, z=0.0))
    _goto_deck(page, live_kiosk_server_with_plates)

    page.locator('.deck-tile[data-name="<b>spot</b>"]').click()

    expect(page.locator(".deck-info-name")).to_have_text("<b>spot</b>")
    expect(page.locator("#deckInfo b")).to_have_count(0)
