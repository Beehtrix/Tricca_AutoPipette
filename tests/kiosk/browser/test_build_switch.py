"""Real-browser coverage of `build.js`: the dev-build marker and the Settings
branch switch (issue #329, ADR-0003).

tapd's `BuildSwitch` runs a fake `tap-branch` (`support/fake_tap_branch.py`),
so a switch is only recorded, never run.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import Page, expect
from support.fake_tap_branch import FakeTapBranch
from support.live_control_plane import LiveControlPlane
from support.live_kiosk_server import LiveKioskServer

from tricca_autopipette.daemon import control_server
from tricca_autopipette.daemon.service import AutoPipetteService

BRANCHES = "dev/foo ddc8d81ded36\nmain 3985116656bb\ndev/bar 0123456789ab\n"


@pytest.fixture
def rig(tmp_path: Path) -> FakeTapBranch:
    rig = FakeTapBranch(tmp_path)
    rig.stdout = BRANCHES
    return rig


@pytest.fixture
def live_control_plane(
    rig: FakeTapBranch, service: AutoPipetteService, monkeypatch: pytest.MonkeyPatch
) -> Iterator[LiveControlPlane]:
    """The shared control plane, with the fake ``tap-branch``.

    Yields:
        The started control plane.
    """
    monkeypatch.setattr(control_server, "BuildSwitch", rig.build)
    plane = LiveControlPlane(service)
    plane.start()
    yield plane
    plane.stop()


def open_settings(page: Page, server: LiveKioskServer) -> None:
    page.goto(server.url)
    page.click('.tab-btn[data-page="settings"]')
    expect(page.locator("#settingsBuild")).to_be_visible()


def test_the_pinned_build_shows_no_marker(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    open_settings(page, live_kiosk_server)
    expect(page.locator("#buildAbout")).to_have_text("Build: pinned 3985116")
    expect(page.locator("#devBuildBar")).to_be_hidden()
    expect(page.locator("html")).not_to_have_class("dev-build")
    expect(page.locator("#buildPinnedRow")).to_be_hidden()


def test_a_branch_shows_the_marker_on_every_tab(
    page: Page, live_kiosk_server: LiveKioskServer, rig: FakeTapBranch
) -> None:
    rig.env.update(TAP_BRANCH="dev/foo", TAP_BRANCH_REV="ddc8d81")
    page.goto(live_kiosk_server.url)
    bar = page.locator("#devBuildBar")
    expect(bar).to_be_visible()
    expect(bar).to_contain_text("Dev build: dev/foo @ ddc8d81")
    expect(page.locator("html")).to_have_class("dev-build")
    page.click('.tab-btn[data-page="move"]')
    expect(bar).to_be_visible()


def test_the_list_offers_only_dev_branches(
    page: Page, live_kiosk_server: LiveKioskServer
) -> None:
    open_settings(page, live_kiosk_server)
    options = page.locator("#buildBranchSelect option")
    expect(options).to_have_text(["dev/foo (ddc8d81)", "dev/bar (0123456)"])
    expect(page.locator("#buildSwitchBtn")).to_be_enabled()


def test_an_unreachable_repository_says_so(
    page: Page, live_kiosk_server: LiveKioskServer, rig: FakeTapBranch
) -> None:
    rig.returncode = 1
    rig.stdout = ""
    rig.stderr = "Can't reach the source repository (https://example/repo).\n"
    open_settings(page, live_kiosk_server)
    expect(page.locator("#buildFeedback")).to_contain_text(
        "Can't reach the source repository"
    )
    expect(page.locator("#buildSwitchBtn")).to_be_disabled()


def test_switch_asks_first_then_starts_the_switch(
    page: Page, live_kiosk_server: LiveKioskServer, rig: FakeTapBranch
) -> None:
    open_settings(page, live_kiosk_server)
    expect(page.locator("#buildBranchSelect option")).to_have_count(2)
    page.select_option("#buildBranchSelect", "dev/bar")
    page.click("#buildSwitchBtn")
    question = page.locator("#settingsBuild .confirm-question")
    expect(question).to_contain_text("Switch to dev/bar (0123456)?")
    expect(question).to_contain_text("Blank for about 20 s.")
    assert not any("--detach" in call for call in rig.calls)

    rig.stdout = "Switching to branch dev/bar in the background\n"
    page.click("#settingsBuild .confirm-yes")
    expect(page.locator("#noticeLine")).to_contain_text("Switching to dev/bar")
    assert rig.calls[-1][-2:] == ["--detach", "dev/bar"]


def test_back_to_pinned_from_the_marker(
    page: Page, live_kiosk_server: LiveKioskServer, rig: FakeTapBranch
) -> None:
    rig.env.update(TAP_BRANCH="dev/foo", TAP_BRANCH_REV="ddc8d81")
    page.goto(live_kiosk_server.url)
    page.click("#devBuildPinnedBtn")
    rig.stdout = "Switching to the pinned build in the background\n"
    page.click("#devBuildBar .confirm-yes")
    expect(page.locator("#noticeLine")).to_contain_text("Switching to the pinned build")
    assert rig.calls[-1][-2:] == ["--pinned", "--detach"]


def test_a_failed_switch_shows_once(
    page: Page, live_kiosk_server: LiveKioskServer, rig: FakeTapBranch
) -> None:
    rig.result_file.write_text(
        json.dumps({
            "target": "dev/foo",
            "rev": "ddc8d81",
            "ok": False,
            "reverted": True,
            "message": "Switch to dev/foo failed; back on the pinned build.",
            "log": "ModuleNotFoundError: No module named 'newdep'",
            "finished": "2026-12-07T14:56:22-06:00",
        })
    )
    page.goto(live_kiosk_server.url)
    notice = page.locator("#noticeLine")
    expect(notice).to_have_text("Switch to dev/foo failed; back on the pinned build.")

    page.reload()
    page.click('.tab-btn[data-page="settings"]')
    expect(page.locator("#buildLastSummary")).to_contain_text("failed")
    expect(page.locator("#buildLastLog")).to_have_text(
        "ModuleNotFoundError: No module named 'newdep'"
    )
    expect(notice).to_have_text("")


def test_off_a_rig_switching_is_not_offered(
    page: Page, live_kiosk_server: LiveKioskServer, rig: FakeTapBranch
) -> None:
    rig.tool.unlink()
    open_settings(page, live_kiosk_server)
    expect(page.locator("#buildAbout")).to_contain_text("not available")
    expect(page.locator("#buildControls")).to_be_hidden()
