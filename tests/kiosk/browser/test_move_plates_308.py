"""Real-browser coverage of the Move page's plate work from issue #308.

- Jog: the plate buttons are left/right arrows, pointing the way the
  drawer's `opens` says it moves on the Deck map (left = X+), flipping with
  the selected plate; with no `opens` they act as `left`, with a hint.
- Go to: one field per plate beside X/Y/Z. Typed plates move first, in
  plate order, each an absolute `/plate_move`, then the XYZ move; Go stops
  at the first refusal, and a value that isn't a number or is outside the
  plate's travel is refused before anything is sent.
- Location: each drawer's stops are listed after the named locations; one
  moves its plate to that stop.
"""

from __future__ import annotations

import re
from typing import Any, cast

import pytest

pytest.importorskip("playwright")

from fakes.fake_moonraker_state import FakeMoonrakerState
from fakes.fake_websocket_client import FakeWebSocketClient
from playwright.sync_api import Page, Request, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.daemon.moonraker_state import AxisConfig, PlateAxis

ERROR = re.compile(r"\berror\b")

AXES = AxisConfig(
    plates=(
        PlateAxis("plate1", "U", 0.0, 407.0, (0.0, 407.0)),
        PlateAxis("plate2", "V", 0.0, 407.0, (0.0, 407.0)),
        PlateAxis("plate3", "W", 0.0, 407.0, (0.0, 407.0)),
    ),
    z_safe=0.0,
    park_tol=0.1,
)

# plate1 opens left, plate2 right, plate3 has no drawer (so no `opens`).
DRAWERS: dict[str, Any] = {
    "drawers": {
        "plate1": {
            "stops": {"load": 0, "pipette": 407},
            "pipetting": ["pipette"],
            "opens": "left",
        },
        "plate2": {
            "stops": {"load": 0, "covered": 162},
            "pipetting": [],
            "opens": "right",
        },
    }
}


def _setup(plane: LiveControlPlane, *, homed_plates: set[str] | None = None) -> None:
    fake = plane.service.moonraker_state
    assert isinstance(fake, FakeMoonrakerState)
    fake.axis_config = AXES  # type: ignore[misc]
    fake.set_homed(True)
    fake.homed_plates = (
        {"plate1", "plate2", "plate3"} if homed_plates is None else homed_plates
    )
    fake.positions = {"U": 100.0, "V": 200.0, "W": 0.0, "Z": 0.0}
    lm = plane.service._autopipette.location_manager
    lm.set_axis_config(AXES)
    lm.apply_locations_data(DRAWERS, source="drawers.json")


def _open_move(page: Page, server: LiveKioskServer, plane: LiveControlPlane) -> None:
    page.goto(server.url)
    page.click('.tab-btn[data-page="move"]')
    # Klipper reports xyz homed, which enables the jog buttons (issue #282).
    assert isinstance(plane.service.client, FakeWebSocketClient)
    plane.service.client.trigger_notification(
        "notify_status_update",
        [{"toolhead": {"position": [0.0, 0.0, 0.0, 0.0], "homed_axes": "xyz"}}, 1.0],
    )
    expect(page.locator("#movePlateCol")).to_be_visible()


# ── Jog ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("plate", "button", "target", "word"),
    [
        ("plate1", ".plate-left", "-10", "out"),  # opens left: left is out
        ("plate1", ".plate-right", "10", "in"),
        ("plate2", ".plate-left", "10", "in"),  # opens right: left is in
        ("plate2", ".plate-right", "-10", "out"),
        ("plate3", ".plate-left", "-10", "out"),  # no `opens`: acts as left
    ],
)
def test_plate_arrows_point_the_way_the_drawer_moves(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
    plate: str,
    button: str,
    target: str,
    word: str,
) -> None:
    _setup(live_control_plane)
    _open_move(page, live_kiosk_server_with_moonraker, live_control_plane)
    page.click(f'.plate-sel-btn[data-plate="{plate}"]')
    page.click('.step-btn[data-step="10"]')

    # The meaning is on the button, not in a tooltip (#290).
    expect(page.locator(button)).to_have_text(re.compile(word, re.IGNORECASE))
    with page.expect_request("**/plate_move") as request:
        page.click(button)

    body = cast("dict[str, Any]", request.value.post_data_json)
    assert body == {"plate": plate, "target": target, "rel": True}


def test_plate_arrows_are_left_and_right_icons(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _setup(live_control_plane)
    _open_move(page, live_kiosk_server_with_moonraker, live_control_plane)

    expect(page.locator(".plate-left use")).to_have_attribute("href", "#i-left")
    expect(page.locator(".plate-right use")).to_have_attribute("href", "#i-right")


def test_a_plate_without_a_direction_shows_a_hint(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _setup(live_control_plane)
    _open_move(page, live_kiosk_server_with_moonraker, live_control_plane)
    page.click('.plate-sel-btn[data-plate="plate1"]')
    expect(page.locator("#plateDirHint")).to_be_hidden()

    page.click('.plate-sel-btn[data-plate="plate3"]')

    expect(page.locator("#plateDirHint")).to_be_visible()
    expect(page.locator("#plateDirHint")).to_contain_text("direction not set")


# ── Go to ──────────────────────────────────────────────────────────────────


def _open_goto(page: Page, server: LiveKioskServer, plane: LiveControlPlane) -> None:
    _open_move(page, server, plane)
    page.click('.move-view-btn[data-view="goto"]')


def test_go_to_has_a_blank_field_per_plate_with_its_live_position(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _setup(live_control_plane)
    _open_goto(page, live_kiosk_server_with_moonraker, live_control_plane)

    fields = page.locator("#movePlateFields input")
    expect(fields).to_have_count(3)
    expect(fields.nth(1)).to_have_value("")
    expect(fields.nth(1)).to_have_attribute("placeholder", "200.00")


def test_go_moves_only_the_typed_plate(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _setup(live_control_plane)
    _open_goto(page, live_kiosk_server_with_moonraker, live_control_plane)
    page.fill('#movePlateFields input[data-plate="plate2"]', "150")

    go = page.locator("#moveAbsGoBtn")
    expect(go).to_have_text("Go to plate2 150")
    with page.expect_request("**/plate_move") as request:
        go.click()

    assert request.value.post_data_json == {"plate": "plate2", "target": "150"}
    expect(page.locator('#movePlateFields input[data-plate="plate2"]')).to_have_value(
        ""
    )


def test_plates_move_before_xyz(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _setup(live_control_plane)
    _open_goto(page, live_kiosk_server_with_moonraker, live_control_plane)
    sent: list[str] = []

    def record(request: Request) -> None:
        if request.method == "POST":
            sent.append(request.url.rsplit("/", 1)[-1])

    page.on("request", record)
    page.fill("#moveXInput", "10")
    page.fill('#movePlateFields input[data-plate="plate3"]', "5")
    page.fill('#movePlateFields input[data-plate="plate1"]', "300")
    expect(page.locator("#moveAbsGoBtn")).to_have_text(
        "Go to X 10 · Y stay · Z stay · plate1 300 · plate3 5"
    )

    with page.expect_response("**/move"):
        page.click("#moveAbsGoBtn")

    assert sent == ["plate_move", "plate_move", "move"]


def test_a_refused_plate_move_stops_the_rest_and_keeps_the_fields(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    # plate2 isn't homed in tapd, so its move is refused.
    _setup(live_control_plane, homed_plates={"plate1", "plate3"})
    _open_goto(page, live_kiosk_server_with_moonraker, live_control_plane)
    sent: list[str] = []
    page.on(
        "request",
        lambda r: sent.append(r.url.rsplit("/", 1)[-1]) if r.method == "POST" else None,
    )
    page.fill("#moveXInput", "10")
    page.fill('#movePlateFields input[data-plate="plate2"]', "150")

    page.click("#moveAbsGoBtn")

    feedback = page.locator("#moveAbsFeedback")
    expect(feedback).to_have_class(ERROR)
    expect(feedback).to_contain_text("plate2")
    assert sent == ["plate_move"]
    expect(page.locator("#moveXInput")).to_have_value("10")
    expect(page.locator('#movePlateFields input[data-plate="plate2"]')).to_have_value(
        "150"
    )


def test_a_plate_target_outside_its_travel_is_refused_before_sending(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _setup(live_control_plane)
    _open_goto(page, live_kiosk_server_with_moonraker, live_control_plane)

    page.fill('#movePlateFields input[data-plate="plate1"]', "500")

    go = page.locator("#moveAbsGoBtn")
    expect(go).to_be_disabled()
    expect(go).to_have_text("Go: plate1 must be 0 to 407")


# ── Location ───────────────────────────────────────────────────────────────


def test_location_lists_drawer_stops_and_goes_to_one(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _setup(live_control_plane)
    _open_move(page, live_kiosk_server_with_moonraker, live_control_plane)
    page.click('.move-view-btn[data-view="loc"]')

    group = page.locator('#moveLocSelect optgroup[label="plate1"]')
    expect(group.locator("option")).to_have_text([
        "plate1 · load (0 mm)",
        "plate1 · pipette (407 mm)",
    ])
    expect(page.locator('#moveLocSelect optgroup[label="plate3"]')).to_have_count(0)

    page.select_option("#moveLocSelect", label="plate1 · pipette (407 mm)")
    expect(page.locator("#moveLocWells")).to_be_hidden()
    expect(page.locator("#moveLocGoBtn")).to_have_text("Go to plate1 pipette")
    with page.expect_request("**/plate_move") as request:
        page.click("#moveLocGoBtn")

    assert request.value.post_data_json == {"plate": "plate1", "target": "pipette"}


def test_go_to_and_its_feedback_fit_the_touch_screen_with_six_plates(
    page: Page,
    live_kiosk_server_with_moonraker: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    _setup(live_control_plane)
    fake = live_control_plane.service.moonraker_state
    assert isinstance(fake, FakeMoonrakerState)
    fake.axis_config = AxisConfig(  # type: ignore[misc]
        plates=tuple(
            PlateAxis(f"plate{i + 1}", "UVWABC"[i], 0.0, 407.0, (0.0, 407.0))
            for i in range(6)
        ),
        z_safe=0.0,
        park_tol=0.1,
    )
    page.set_viewport_size({"width": 800, "height": 480})
    _open_goto(page, live_kiosk_server_with_moonraker, live_control_plane)
    expect(page.locator("#movePlateFields input")).to_have_count(6)
    page.evaluate("document.getElementById('moveAbsFeedback').textContent = 'Moving…'")

    page_box = page.locator("#page-move").bounding_box()
    feedback = page.locator("#moveAbsFeedback").bounding_box()
    assert page_box is not None and feedback is not None
    assert feedback["y"] + feedback["height"] <= page_box["y"] + page_box["height"]
