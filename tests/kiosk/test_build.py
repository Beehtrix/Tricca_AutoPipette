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
