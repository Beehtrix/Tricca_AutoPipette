"""Real-browser coverage of a failed immediate job on the header pill.

A Home (or any command outside a protocol) that Klipper cancels or errors
rides ``notify_run_status`` as ``last_job`` (issue #187); the pill shows
Klipper's message as an error.
"""

from __future__ import annotations

import re
from typing import cast

import pytest

pytest.importorskip("playwright")

from fakes.fake_moonraker_state import FakeMoonrakerState
from playwright.sync_api import Page, expect
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

PANEL = {"width": 800, "height": 480}
# Klipper's own wording for a Home it refused; long enough to need the whole
# pill's width on the 800x480 touch layout (issue #355).
LONG_MESSAGE = (
    "Move out of range: -12.500 20.000 5.000 [0.000] on a Home that Klipper refused"
)

# What the header and the pill actually measure on screen, so a widened header
# is a failing test rather than something only a person notices.
LAYOUT = """() => {
  const box = (id) => {
    const r = document.getElementById(id).getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
            width: r.width, height: r.height};
  };
  const label = document.getElementById('statusPillLabel');
  const header = document.querySelector('header');
  const page = document.querySelector('.shell');
  return {
    home: box('homeBtn'),
    stop: box('stopBtn'),
    pill: box('statusPill'),
    label: box('statusPillLabel'),
    lines: Math.round(label.getBoundingClientRect().height
      / parseFloat(getComputedStyle(label).lineHeight)),
    header: {scrollWidth: header.scrollWidth, clientWidth: header.clientWidth},
    shell: {scrollWidth: page.scrollWidth, clientWidth: page.clientWidth},
  };
}"""


def _push_last_job(plane: LiveControlPlane, state: str, message: str) -> None:
    plane.service._last_job = {
        "filename": "home_all.gcode",
        "state": state,
        "message": message,
    }
    plane.service._broadcast_status()


def test_a_failed_home_shows_klippers_message(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server.url)
    expect(page.locator("#statusPillLabel")).to_have_text("Idle")

    _push_last_job(
        live_control_plane, "cancelled", "Endstop z3 still triggered after retract"
    )

    expect(page.locator("#statusPillLabel")).to_have_text(
        "Endstop z3 still triggered after retract"
    )
    expect(page.locator("#statusPill")).to_have_class(re.compile(r"\berror\b"))


def test_a_long_failed_job_message_keeps_home_out_from_under_stop(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    # A long reason must not widen the header past the STOP corner: Home has
    # to stay tappable at 800x480 whatever Klipper's message says (#355).
    page.set_viewport_size(PANEL)  # type: ignore[arg-type]
    page.goto(live_kiosk_server.url)

    _push_last_job(live_control_plane, "cancelled", LONG_MESSAGE)

    expect(page.locator("#statusPillLabel")).to_have_text(LONG_MESSAGE)
    layout = page.evaluate(LAYOUT)
    assert layout["home"]["right"] <= layout["stop"]["left"], layout
    assert layout["header"]["scrollWidth"] <= layout["header"]["clientWidth"] + 1, (
        layout
    )
    assert layout["shell"]["scrollWidth"] <= layout["shell"]["clientWidth"], layout
    # The reason still shows: the pill keeps its width and two lines of text.
    assert layout["label"]["width"] > 0, layout
    assert layout["label"]["right"] <= layout["pill"]["right"], layout
    assert layout["lines"] <= 2, layout


def test_tapping_the_pill_shows_the_whole_message(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    # Two clamped lines can clip the reason, so the pill itself opens it in
    # full on the notice line (#355).
    page.set_viewport_size(PANEL)  # type: ignore[arg-type]
    page.goto(live_kiosk_server.url)
    _push_last_job(live_control_plane, "cancelled", LONG_MESSAGE)
    expect(page.locator("#statusPillLabel")).to_have_text(LONG_MESSAGE)

    page.click("#statusPill")

    notice = page.locator("#noticeLine")
    expect(notice).to_contain_text(LONG_MESSAGE)
    notice.click()
    expect(notice).to_have_text("")


def test_a_completed_job_leaves_the_pill_alone(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    page.goto(live_kiosk_server.url)

    _push_last_job(live_control_plane, "cancelled", "Endstop z3 still triggered")
    expect(page.locator("#statusPill")).to_have_class(re.compile(r"\berror\b"))
    _push_last_job(live_control_plane, "completed", "")

    expect(page.locator("#statusPillLabel")).to_have_text("Idle")
    expect(page.locator("#statusPill")).to_have_class(re.compile(r"\bidle\b"))


def test_a_klipper_shutdown_shows_on_the_pill(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    # Klipper sends nothing while shut down; the pill must say so (#258).
    page.goto(live_kiosk_server.url)
    expect(page.locator("#statusPillLabel")).to_have_text("Idle")
    state = cast("FakeMoonrakerState", live_control_plane.service.moonraker_state)
    state.klippy_state, state.klippy_message = "shutdown", "Emergency stop"

    live_control_plane.service._broadcast_status()

    expect(page.locator("#statusPillLabel")).to_have_text("Klipper shutdown")
    expect(page.locator("#statusPill")).to_have_attribute("title", "Emergency stop")
    expect(page.locator("#statusPill")).to_have_class(re.compile(r"\berror\b"))


def test_a_klipper_not_yet_heard_from_shows_waiting(
    page: Page,
    live_kiosk_server: LiveKioskServer,
    live_control_plane: LiveControlPlane,
) -> None:
    # tapd reads Klipper `unknown` until Moonraker reports it (#303).
    page.goto(live_kiosk_server.url)
    expect(page.locator("#statusPillLabel")).to_have_text("Idle")
    state = cast("FakeMoonrakerState", live_control_plane.service.moonraker_state)
    state.klippy_state = "unknown"

    live_control_plane.service._broadcast_status()

    expect(page.locator("#statusPillLabel")).to_have_text("Waiting for Klipper")
    expect(page.locator("#statusPill")).to_have_class(re.compile(r"\berror\b"))
