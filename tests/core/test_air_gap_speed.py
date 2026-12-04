"""Air gaps are drawn at the dispense speed, liquid at the aspirate speed.

Pre- and post-aspirate air gaps (and the fresh gaps drawn after a prewet or
between split dispenses) are only air, so they run at ``speed_dispense``
(Tyson's technique, ``83901f3a``/``68263610``) rather than the slow
``speed_aspirate`` that meters liquid. Liquid draws pass no speed, so they keep
the configured aspirate speed.
"""

from __future__ import annotations

from typing import Any

from tricca_autopipette.core.autopipette import AutoPipette, DispenseTarget
from tricca_autopipette.core.pipette_models import FluidDisplacement, TipState

ASP = FluidDisplacement.aspiration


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


def test_pre_and_post_gaps_use_the_dispense_speed(
    pipette_with_plates: AutoPipette,
) -> None:
    ap = pipette_with_plates
    calls = _record_syringe(ap)

    _aspirate(ap)

    fast = ap.syringe.speed_dispense
    assert [(d, v, s) for d, v, s in calls if d == ASP] == [
        (ASP, 4.0, fast),
        (ASP, 20.0, None),
        (ASP, 2.0, fast),
    ]


def test_prewet_redrawn_gap_uses_the_dispense_speed_but_prewet_liquid_does_not(
    pipette_with_plates: AutoPipette,
) -> None:
    ap = pipette_with_plates
    calls = _record_syringe(ap)

    _aspirate(ap, prewet_cycles=1)

    fast = ap.syringe.speed_dispense
    assert [(v, s) for d, v, s in calls if d == ASP] == [
        (4.0, fast),  # cushion for the prewet
        (3.0, None),  # prewet liquid
        (4.0, fast),  # fresh pre-gap after the cushion is pushed out
        (20.0, None),  # the aspirate itself
        (2.0, fast),  # post-gap
    ]


def test_post_gap_redrawn_between_splits_uses_the_dispense_speed(
    pipette_with_plates: AutoPipette,
) -> None:
    ap = pipette_with_plates
    _aspirate(ap)
    calls = _record_syringe(ap)

    ap.dispense_to([
        DispenseTarget("plate_a", 0, 1, 5.0),
        DispenseTarget("plate_a", 0, 2, None),
    ])

    fast = ap.syringe.speed_dispense
    redraw = [(v, s) for d, v, s in calls if d == ASP]
    assert redraw == [(2.0, fast)]
