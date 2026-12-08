"""Well dip trackers reset at protocol start, and ``reset_dip`` (issue #323).

The cylinder dip strategy advances each well's ``dip_curr`` as liquid is
removed. Every run assumes fresh stocks, so a real run and a dry run both
start from ``dip_top``; a rolled-back or dry run leaves the trackers as
they were.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fakes.fake_moonraker_state import FakeMoonrakerState

from tricca_autopipette.commands.tap_cmd_parsers import CoorArgs, ResetPlateArgs
from tricca_autopipette.core.pipette_constants import DefaultPaths
from tricca_autopipette.core.pipette_exceptions import NotALocationError
from tricca_autopipette.core.plates import Plate
from tricca_autopipette.daemon.service import AutoPipetteService

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "protocols"


# pyright doesn't model autouse fixtures, so it sees this as never called.
@pytest.fixture(autouse=True)
def _use_fixture_protocols_dir(  # pyright: ignore[reportUnusedFunction]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(DefaultPaths, "DIR_PROTOCOL", FIXTURES_DIR)


def _set_homed(service: AutoPipetteService) -> None:
    assert isinstance(service.moonraker_state, FakeMoonrakerState)
    service.moonraker_state.set_homed(True)


def _plate(service: AutoPipetteService, name: str) -> Plate:
    plate = service._autopipette.location_manager.locations[name]
    assert isinstance(plate, Plate)
    return plate


def _lower(plate: Plate) -> None:
    for well in plate.wells:
        well.dip_curr = well.dip_top + 3.0


def _at_top(plate: Plate) -> bool:
    return all(well.dip_curr == well.dip_top for well in plate.wells)


class TestResetDip:
    def test_resets_one_plate(self, service_with_plates: AutoPipetteService) -> None:
        plate = _plate(service_with_plates, "plate_a")
        _lower(plate)

        result = service_with_plates.reset_dip(ResetPlateArgs(name="plate_a"))

        assert result.ok is True
        assert _at_top(plate)

    def test_refuses_an_unknown_name(self, service: AutoPipetteService) -> None:
        result = service.reset_dip(ResetPlateArgs(name="nope"))

        assert result.ok is False
        assert "not found" in result.message

    def test_refuses_a_tipbox(self, service_with_plates: AutoPipetteService) -> None:
        result = service_with_plates.reset_dip(ResetPlateArgs(name="tipbox"))

        assert result.ok is False

    def test_refuses_a_coordinate(self, service: AutoPipetteService) -> None:
        service.coor(CoorArgs(name="bench", x=1.0, y=2.0, z=3.0))

        result = service.reset_dip(ResetPlateArgs(name="bench"))

        assert result.ok is False

    def test_runs_from_the_kiosk_commands_page(
        self, service_with_plates: AutoPipetteService
    ) -> None:
        plate = _plate(service_with_plates, "plate_a")
        _lower(plate)

        result = service_with_plates.command("reset_dip plate_a")

        assert result.ok is True
        assert _at_top(plate)


class TestResetAtProtocolStart:
    def test_a_run_starts_from_dip_top(
        self, service_with_plates: AutoPipetteService
    ) -> None:
        _set_homed(service_with_plates)
        plate = _plate(service_with_plates, "plate_a")
        _lower(plate)

        service_with_plates._run_protocol_sync("normal.pipette")

        assert _at_top(plate)

    def test_a_compile_time_failure_restores_the_trackers(
        self, service_with_plates: AutoPipetteService
    ) -> None:
        _set_homed(service_with_plates)
        plate = _plate(service_with_plates, "plate_a")
        _lower(plate)
        before = [well.dip_curr for well in plate.wells]

        with pytest.raises(NotALocationError):
            service_with_plates._run_protocol_sync("compile_fail.pipette")

        assert [well.dip_curr for well in plate.wells] == before

    def test_a_dry_run_starts_from_dip_top_and_leaves_them_alone(
        self, service_with_plates: AutoPipetteService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plate = _plate(service_with_plates, "plate_a")
        _lower(plate)
        before = [well.dip_curr for well in plate.wells]
        seen: list[bool] = []
        original = service_with_plates._dispatch_protocol_line_for_validation

        def _spy(*args: object, **kwargs: object) -> object:
            seen.append(_at_top(plate))
            return original(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(
            service_with_plates, "_dispatch_protocol_line_for_validation", _spy
        )

        service_with_plates.validate_protocol("normal.pipette")

        assert seen
        assert all(seen)
        assert [well.dip_curr for well in plate.wells] == before
