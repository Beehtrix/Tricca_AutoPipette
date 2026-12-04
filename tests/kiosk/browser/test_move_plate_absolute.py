"""Real-browser coverage of the Move page's absolute drawer move panel.

The panel acts on the plate picked beside Z: a named stop (from the plate's
``drawers`` entry, reported by `/plates`) or a typed position in mm, both
through `POST /plate_move` without ``rel``. The route's status mapping is
covered in `tests/kiosk/test_move.py`; the jog column in
`test_move_plate_jog.py`.
"""

from __future__ import annotations

import re
from typing import Any, cast

import pytest

pytest.importorskip("playwright")

from fakes.fake_moonraker_state import FakeMoonrakerState
from playwright.sync_api import Page, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.daemon.moonraker_state import AxisConfig, PlateAxis

PLATE_AXES = AxisConfig(
    plates=(
        PlateAxis("plate1", "U", 0.0, 350.0, (0.0, 350.0)),
        PlateAxis("plate2", "V", 0.0, 350.0, (0.0, 120.0, 350.0)),
    ),
    z_safe=0.0,
    park_tol=0.1,
)

DECK: dict[str, Any] = {
    "drawers": {
        "plate2": {
            "stops": {"work_b": 120, "work_a": 0, "cover": 300},
            "pipetting": ["work_a", "work_b"],
        },
    },
}


def _with_plates(plane: LiveControlPlane, *, homed: bool = True) -> None:
    fake = plane.service.moonraker_state
    assert isinstance(fake, FakeMoonrakerState)
    fake.axis_config = PLATE_AXES  # type: ignore[misc]
    fake.set_homed(homed)
    fake.homed_plates = {"plate1", "plate2"} if homed else set()
    fake.positions = {"U": 100.0, "V": 200.0, "Z": 0.0}
    locations = plane.service._autopipette.location_manager
    locations.set_axis_config(PLATE_AXES)
    locations.apply_locations_data(DECK, source="deck.json")


def _open_move(page: Page, server: LiveKioskServer) -> None:
    page.goto(server.url)
    page.click('.tab-btn[data-page="move"]')


def test_panel_hidden_without_plates(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    _open_move(page, live_kiosk_server)

    expect(page.locator("#movePanelPlate")).to_have_count(1)
    expect(page.locator("#movePanelPlate")).to_be_hidden()


def test_panel_follows_the_selected_plate_and_lists_its_stops_by_position(
    page: Page, live_kiosk_server: LiveKioskServer, live_control_plane: LiveControlPlane
) -> None:
    _with_plates(live_control_plane)
    _open_move(page, live_kiosk_server)

    expect(page.locator("#plateAbsName")).to_have_text("plate1")
    # plate1 has no drawers entry: nothing to pick but the typed position.
    expect(page.locator("#plateStopSelect option")).to_have_text(["Select a stop…"])

    page.click('.plate-sel-btn[data-plate="plate2"]')

    expect(page.locator("#plateAbsName")).to_have_text("plate2")
    expect(page.locator("#plateStopSelect option")).to_have_text([
        "Select a stop…",
        "work_a (0 mm)",
        "work_b (120 mm)",
        "cover (300 mm)",
    ])


def test_go_to_a_stop_sends_its_name_as_an_absolute_move(
    page: Page, live_kiosk_server: LiveKioskServer, live_control_plane: LiveControlPlane
) -> None:
    _with_plates(live_control_plane)
    _open_move(page, live_kiosk_server)
    page.click('.plate-sel-btn[data-plate="plate2"]')
    go = page.locator("#plateStopGoBtn")
    expect(go).to_be_disabled()

    page.select_option("#plateStopSelect", "work_b")
    expect(go).to_have_text("Go to work_b")
    with page.expect_request("**/plate_move") as request:
        go.click()

    body = cast("dict[str, Any]", request.value.post_data_json)
    assert body == {"plate": "plate2", "target": "work_b"}
    expect(page.locator("#plateAbsFeedback")).to_contain_text("120")


def test_go_to_a_typed_position_is_absolute_and_clears_the_field(
    page: Page, live_kiosk_server: LiveKioskServer, live_control_plane: LiveControlPlane
) -> None:
    _with_plates(live_control_plane)
    _open_move(page, live_kiosk_server)
    page.click('.plate-sel-btn[data-plate="plate1"]')
    field = page.locator("#plateAbsInput")
    go = page.locator("#plateAbsGoBtn")
    expect(go).to_be_disabled()
    expect(go).to_have_text("Go: type a position")
    # The live position is only the grey placeholder, never the value.
    expect(field).to_have_attribute("placeholder", "100.00")
    expect(field).to_have_value("")

    field.fill("42.5")
    expect(go).to_have_text("Go to 42.5 mm")
    with page.expect_request("**/plate_move") as request:
        go.click()

    body = cast("dict[str, Any]", request.value.post_data_json)
    assert body == {"plate": "plate1", "target": "42.5"}
    expect(field).to_have_value("")
    expect(go).to_be_disabled()


def test_clear_empties_the_typed_position(
    page: Page, live_kiosk_server: LiveKioskServer, live_control_plane: LiveControlPlane
) -> None:
    _with_plates(live_control_plane)
    _open_move(page, live_kiosk_server)

    page.fill("#plateAbsInput", "10")
    expect(page.locator("#plateAbsGoBtn")).to_be_enabled()
    page.click("#plateAbsClearBtn")

    expect(page.locator("#plateAbsInput")).to_have_value("")
    expect(page.locator("#plateAbsGoBtn")).to_be_disabled()


def test_a_refused_move_shows_the_reason_and_keeps_the_typed_position(
    page: Page, live_kiosk_server: LiveKioskServer, live_control_plane: LiveControlPlane
) -> None:
    _with_plates(live_control_plane, homed=False)
    _open_move(page, live_kiosk_server)

    page.fill("#plateAbsInput", "50")
    page.click("#plateAbsGoBtn")

    feedback = page.locator("#plateAbsFeedback")
    expect(feedback).to_have_class(re.compile(r"\berror\b"))
    expect(feedback).to_contain_text(re.compile(r"not homed", re.I))
    expect(page.locator("#plateAbsInput")).to_have_value("50")


def test_a_position_outside_travel_is_refused_by_the_daemon(
    page: Page, live_kiosk_server: LiveKioskServer, live_control_plane: LiveControlPlane
) -> None:
    _with_plates(live_control_plane)
    _open_move(page, live_kiosk_server)

    page.fill("#plateAbsInput", "999")
    page.click("#plateAbsGoBtn")

    feedback = page.locator("#plateAbsFeedback")
    expect(feedback).to_have_class(re.compile(r"\berror\b"))
    expect(feedback).to_contain_text("outside")
