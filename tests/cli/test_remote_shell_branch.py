"""`tap`'s `branch` command: the build switch from the shell (issue #329).

Client parity with the kiosk's Settings branch switch. The daemon's
`BuildSwitch` gets a fake `tap-branch`, so nothing here touches the rig.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from support.fake_tap_branch import FakeTapBranch
from support.live_control_plane import LiveControlPlane

from tricca_autopipette.cli.remote_shell import RemoteTapShell
from tricca_autopipette.daemon import control_server
from tricca_autopipette.daemon.service import AutoPipetteService


@pytest.fixture
def rig(tmp_path: Path) -> FakeTapBranch:
    return FakeTapBranch(tmp_path)


@pytest.fixture
def shell(
    rig: FakeTapBranch, service: AutoPipetteService, monkeypatch: pytest.MonkeyPatch
) -> Iterator[RemoteTapShell]:
    monkeypatch.setattr(control_server, "BuildSwitch", rig.build)
    plane = LiveControlPlane(service)
    plane.start()
    tap = RemoteTapShell(plane.url)
    tap.stdout = io.StringIO()
    tap.preloop()
    tap.stdout = io.StringIO()
    yield tap
    tap.postloop()
    plane.stop()


def output(shell: RemoteTapShell) -> str:
    stdout = shell.stdout
    assert isinstance(stdout, io.StringIO)
    return stdout.getvalue()


def test_branch_shows_the_running_build(shell: RemoteTapShell) -> None:
    shell.onecmd_plus_hooks("branch")
    assert "pinned 3985116" in output(shell)


def test_branch_shows_a_failed_last_switch(
    shell: RemoteTapShell, rig: FakeTapBranch
) -> None:
    rig.result_file.write_text(
        json.dumps({
            "target": "dev/foo",
            "ok": False,
            "message": "Switch to dev/foo failed; back on the pinned build.",
            "finished": "2026-12-07T14:56:22-06:00",
        })
    )
    shell.onecmd_plus_hooks("branch")
    out = output(shell)
    assert "Last switch (2026-12-07T14:56:22-06:00): failed" in out
    assert "Switch to dev/foo failed; back on the pinned build." in out


def test_branch_list_prints_every_branch(
    shell: RemoteTapShell, rig: FakeTapBranch
) -> None:
    rig.stdout = "dev/foo ddc8d81ded36\nmain 3985116656bb\n"
    shell.onecmd_plus_hooks("branch list")
    out = output(shell)
    assert rig.calls[-1][-1] == "--list"
    assert "dev/foo  ddc8d81" in out
    assert "main  3985116" in out


def test_branch_name_switches(shell: RemoteTapShell, rig: FakeTapBranch) -> None:
    rig.stdout = "Switching to branch dev/foo in the background\n"
    shell.onecmd_plus_hooks("branch dev/foo")
    assert rig.calls[-1][-2:] == ["--detach", "dev/foo"]
    assert "Switching to branch dev/foo" in output(shell)


def test_branch_pinned_switches_back(shell: RemoteTapShell, rig: FakeTapBranch) -> None:
    rig.stdout = "Switching to the pinned build in the background\n"
    shell.onecmd_plus_hooks("branch pinned")
    assert rig.calls[-1][-2:] == ["--pinned", "--detach"]


def test_branch_reports_a_refusal(shell: RemoteTapShell, rig: FakeTapBranch) -> None:
    rig.returncode = 1
    rig.stderr = "A job is printing. Not restarting tapd.\n"
    shell.onecmd_plus_hooks("branch dev/foo")
    assert "A job is printing" in output(shell)


# ── developer mode (#330) ───────────────────────────────────────────────


def test_developer_mode_off_hides_the_branch_switch_from_tap_too(
    shell: RemoteTapShell, rig: FakeTapBranch
) -> None:
    shell.onecmd_plus_hooks("developer_mode_off")
    assert "Developer mode off" in output(shell)
    assert not rig.mode_file.exists()
    shell.onecmd_plus_hooks("branch list")
    shell.onecmd_plus_hooks("branch dev/foo")
    assert output(shell).count("Developer mode is off.") == 2
    assert rig.calls == []


def test_branch_status_names_developer_mode(
    shell: RemoteTapShell, rig: FakeTapBranch
) -> None:
    shell.onecmd_plus_hooks("branch")
    assert "Developer mode: on" in output(shell)
    rig.mode_file.unlink()
    shell.onecmd_plus_hooks("branch")
    assert "Developer mode: off" in output(shell)


def test_tap_cannot_turn_developer_mode_on(shell: RemoteTapShell) -> None:
    """Owner decision (#330): only the kiosk's seven taps turn it on."""
    assert not any("developer_mode_on" in name for name in shell.get_all_commands())
