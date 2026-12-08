"""Air gaps are drawn at ``syringe.speed_air_gap``, liquid at ``speed_aspirate``.

Pre- and post-aspirate air gaps, the fresh pre-gap after a prewet and the
post-gap redrawn between split dispenses are only air, so they run at the
pipette's ``speed_air_gap`` (issue #322; Tyson sets it to its dispense speed).
Unset, they fall back to ``speed_aspirate``, so the G-code stays as it was.
Liquid draws pass no speed and keep the aspirate speed.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from tricca_autopipette.core.autopipette import AutoPipette, DispenseTarget
from tricca_autopipette.core.config_writer import high_risk_bounds
from tricca_autopipette.core.pipette_models import (
    AbsolutePlunger,
    FluidDisplacement,
    PipetteSyringeKinematics,
    TipState,
)
from tricca_autopipette.core.volume_converter import VolumeConverter

ASP = FluidDisplacement.aspiration
AIR = 7.5  # mm/s, distinct from every other syringe speed in the fixture


def _record_syringe(ap: AutoPipette) -> list[tuple[Any, float, float | None]]:
    """Log every top-level ``operate_syringe`` call from here on.

    Returns:
        A list filling with ``(direction, vol_ul, speed)``.
    """
    calls: list[tuple[Any, float, float | None]] = []
    original = ap.operate_syringe
    depth = [0]

    def wrapper(direction: Any, vol_ul: float, *args: Any, **kw: Any) -> Any:
        if not depth[0]:
            speed = kw.get("speed", args[1] if len(args) > 1 else None)
            calls.append((direction, vol_ul, speed))
        depth[0] += 1
        try:
            return original(direction, vol_ul, *args, **kw)
        finally:
            depth[0] -= 1

    ap.operate_syringe = wrapper  # type: ignore[method-assign]
    return calls


def _aspirate(ap: AutoPipette, prewet_cycles: int = 0) -> None:
    ap.state.tip_state = TipState.ATTACHED
    ap.aspirate_volume(
        20.0,
        "plate_a",
        src_row=0,
        src_col=0,
        pre_air_gap_ul=4.0,
        post_air_gap_ul=2.0,
        prewet_cycles=prewet_cycles,
        prewet_vol_ul=3.0,
    )


@pytest.fixture
def ap(pipette_with_plates: AutoPipette) -> AutoPipette:
    """``pipette_with_plates`` with ``speed_air_gap`` set.

    Returns:
        The pipette.
    """
    pipette_with_plates.syringe.speed_air_gap = AIR
    return pipette_with_plates


def test_pre_and_post_gaps_use_the_air_speed(ap: AutoPipette) -> None:
    calls = _record_syringe(ap)

    _aspirate(ap)

    assert [(d, v, s) for d, v, s in calls if d == ASP] == [
        (ASP, 4.0, AIR),
        (ASP, 20.0, None),
        (ASP, 2.0, AIR),
    ]


def test_prewet_redrawn_gap_uses_the_air_speed_but_prewet_liquid_does_not(
    ap: AutoPipette,
) -> None:
    calls = _record_syringe(ap)

    _aspirate(ap, prewet_cycles=1)

    assert [(v, s) for d, v, s in calls if d == ASP] == [
        (4.0, AIR),  # cushion for the prewet
        (3.0, None),  # prewet liquid
        (4.0, AIR),  # fresh pre-gap after the cushion is pushed out
        (20.0, None),  # the aspirate itself
        (2.0, AIR),  # post-gap
    ]


def test_post_gap_redrawn_between_splits_uses_the_air_speed(ap: AutoPipette) -> None:
    _aspirate(ap)
    calls = _record_syringe(ap)

    ap.dispense_to([
        DispenseTarget("plate_a", 0, 1, 5.0),
        DispenseTarget("plate_a", 0, 2, None),
    ])

    assert [(v, s) for d, v, s in calls if d == ASP] == [(2.0, AIR)]


def test_unset_air_speed_falls_back_to_the_aspirate_speed(
    pipette_with_plates: AutoPipette,
) -> None:
    ap = pipette_with_plates
    assert ap.syringe.speed_air_gap is None
    calls = _record_syringe(ap)

    _aspirate(ap)

    asp = ap.syringe.speed_aspirate
    assert [s for d, _, s in calls if d == ASP] == [asp, None, asp]


_SPEED = re.compile(r"MANUAL_STEPPER .*MOVE=(\S+) SPEED=(\S+) ")


def test_only_the_air_draws_are_emitted_at_the_air_speed(ap: AutoPipette) -> None:
    """Stage 1: ``SPEED=<speed_air_gap>`` on exactly the four air draws."""
    ap.volume_converter = VolumeConverter([0.0, 100.0], [0.0, 50.0])  # 0.5 mm/μL
    ap.get_gcode()

    _aspirate(ap, prewet_cycles=1)
    ap.dispense_to([
        DispenseTarget("plate_a", 0, 1, 5.0),
        DispenseTarget("plate_a", 0, 2, None),
    ])

    moves = [
        (round(float(m[1]), 6), float(m[2]))
        for g in ap.get_gcode()
        if (m := _SPEED.match(g))
    ]
    # Pre-gap, fresh pre-gap after the prewet, post-gap, post-gap redrawn
    # between the splits: 4 μL = 2 mm and 2 μL = 1 mm, aspiration negative.
    assert [mm for mm, speed in moves if speed == AIR] == [-2.0, -2.0, -1.0, -1.0]
    # The liquid draws keep the aspirate speed.
    assert (-1.5, ap.syringe.speed_aspirate) in moves  # prewet liquid
    assert (-10.0, ap.syringe.speed_aspirate) in moves  # the aspirate


def test_stage2_coordinated_draws_cap_the_plunger_at_the_air_speed(
    ap: AutoPipette,
) -> None:
    ap.volume_converter = VolumeConverter([0.0, 100.0], [0.0, 50.0])
    ap.plunger = AbsolutePlunger("P", -60.0, 0.0, 0.0)
    ap.get_gcode()

    ap.aspirate_volume(
        40.0,
        "plate_a",
        0,
        0,
        pre_air_gap_ul=10.0,
        post_air_gap_ul=4.0,
        prewet_cycles=0,
        air_gap_rise_mm=2.0,
    )

    lines = [g.rstrip("\n") for g in ap.get_gcode()]
    # 10 μL = 5 mm over 2 mm of Z, 4 μL = 2 mm over 2 mm: F = air x 60 x dZ/dP.
    assert f"G1 Z5.0 P-5.0 F{AIR * 60 * 2 / 5}" in lines
    assert f"G1 Z3.0 P-27.0 F{AIR * 60 * 2 / 2}" in lines
    # The liquid is still drawn at the aspirate speed.
    assert f"G1 P-25.0 F{ap.syringe.speed_aspirate * 60}" in lines


def test_merged_params_carry_the_air_speed(pipette_with_plates: AutoPipette) -> None:
    ap = pipette_with_plates
    ap.system_config.pipette.syringe.speed_air_gap = AIR

    ap.apply_config()

    assert ap.syringe.speed_air_gap == AIR


def test_air_speed_is_lead_scaled_like_the_aspirate_speed() -> None:
    for lead in (2.0, 8.0):
        assert high_risk_bounds(
            PipetteSyringeKinematics, "speed_air_gap", lead
        ) == high_risk_bounds(PipetteSyringeKinematics, "speed_aspirate", lead)
