"""Kiosk build routes: the Settings branch switch (issue #329).

Each route forwards one ``build.*`` RPC over a real control plane, whose
``BuildSwitch`` runs a fake ``tap-branch``. The kiosk offers only ``dev/``
branches, its own restriction (``tap`` and ``tap-branch`` take any).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from support.fake_tap_branch import FakeTapBranch
from support.live_control_plane import LiveControlPlane

from tricca_autopipette.daemon import control_server
from tricca_autopipette.daemon.service import AutoPipetteService


@pytest.fixture
def rig(tmp_path: Path) -> FakeTapBranch:
    return FakeTapBranch(tmp_path)


@pytest.fixture
def live_control_plane(
    rig: FakeTapBranch, service: AutoPipetteService, monkeypatch: pytest.MonkeyPatch
) -> Iterator[LiveControlPlane]:
    """The shared fixture's control plane, with the fake ``tap-branch``.

    Yields:
        The started control plane.
    """
    monkeypatch.setattr(control_server, "BuildSwitch", rig.build)
    plane = LiveControlPlane(service)
    plane.start()
    yield plane
    plane.stop()


def test_build_reports_the_running_build(kiosk_client: TestClient) -> None:
    body = kiosk_client.get("/build").json()
    assert body["ok"] is True
    assert body["message"] == "pinned 3985116"
    assert body["data"]["branch"] is None


def test_branches_offers_only_dev_branches(
    kiosk_client: TestClient, rig: FakeTapBranch
) -> None:
    rig.stdout = "dev/foo aaaa\nmain bbbb\nfeat/x cccc\ndev/bar dddd\nmydev/x eeee\n"
    body = kiosk_client.get("/build/branches").json()
    assert body["ok"] is True
    assert body["data"]["branches"] == [
        {"name": "dev/foo", "rev": "aaaa"},
        {"name": "dev/bar", "rev": "dddd"},
    ]


def test_branches_forwards_a_failure(
    kiosk_client: TestClient, rig: FakeTapBranch
) -> None:
    rig.returncode = 1
    rig.stderr = "Can't reach the source repository (https://example/repo).\n"
    body = kiosk_client.get("/build/branches").json()
    assert body["ok"] is False
    assert body["message"].startswith("Can't reach the source repository")


def test_switch_to_a_dev_branch(kiosk_client: TestClient, rig: FakeTapBranch) -> None:
    rig.stdout = "Switching to branch dev/foo in the background\n"
    body = kiosk_client.post("/build/switch", json={"branch": "dev/foo"}).json()
    assert body["ok"] is True
    assert rig.calls[-1][-2:] == ["--detach", "dev/foo"]


@pytest.mark.parametrize("branch", ["main", "feat/x", "mydev/x", "dev"])
def test_switch_refuses_a_branch_outside_dev(
    kiosk_client: TestClient, rig: FakeTapBranch, branch: str
) -> None:
    body = kiosk_client.post("/build/switch", json={"branch": branch}).json()
    assert body["ok"] is False
    assert body["message"] == "The kiosk switches only to dev/ branches."
    assert rig.calls == []


def test_pinned_switches_back(kiosk_client: TestClient, rig: FakeTapBranch) -> None:
    rig.stdout = "Switching to the pinned build in the background\n"
    body = kiosk_client.post("/build/pinned").json()
    assert body["ok"] is True
    assert rig.calls[-1][-2:] == ["--pinned", "--detach"]


# ── developer mode (#330) ───────────────────────────────────────────────


def test_developer_mode_on_and_off(
    kiosk_client: TestClient, rig: FakeTapBranch
) -> None:
    rig.mode_file.unlink()
    assert kiosk_client.get("/build").json()["data"]["developer_mode"] is False
    on = kiosk_client.post("/build/developer_on").json()
    assert on == {"ok": True, "message": "Developer mode on", "data": None}
    assert rig.mode_file.exists()
    again = kiosk_client.post("/build/developer_on").json()
    assert again["message"] == "Already in developer mode"
    off = kiosk_client.post("/build/developer_off").json()
    assert off["message"] == "Developer mode off"
    assert not rig.mode_file.exists()


def test_branches_and_switch_answer_403_while_developer_mode_is_off(
    kiosk_client: TestClient, rig: FakeTapBranch
) -> None:
    """A stale page can't switch once the mode is off."""
    rig.mode_file.unlink()
    rig.stdout = "dev/foo aaaa\n"
    branches = kiosk_client.get("/build/branches")
    switch = kiosk_client.post("/build/switch", json={"branch": "dev/foo"})
    for res in (branches, switch):
        assert res.status_code == 403
        assert res.json()["detail"] == "Developer mode is off."
    assert rig.calls == []


def test_back_to_pinned_works_while_developer_mode_is_off(
    kiosk_client: TestClient, rig: FakeTapBranch
) -> None:
    rig.mode_file.unlink()
    rig.stdout = "Switching to the pinned build in the background\n"
    assert kiosk_client.post("/build/pinned").json()["ok"] is True
