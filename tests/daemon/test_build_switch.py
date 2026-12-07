"""Tests for `daemon/build_switch.py`: the rig's build and branch switch (#329).

`BuildSwitch` drives cb1-autopipette's `tap-branch` through sudo. The tests
replace the subprocess call with a fake runner and the environment with a
dict, so nothing here needs the rig.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tricca_autopipette.daemon.build_switch import BuildSwitch

SUDO = ["/usr/bin/sudo", "-n", "/usr/local/bin/tap-branch"]


class FakeRunner:
    """Records each command and answers with a canned process result."""

    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode
        self.raises: Exception | None = None

    def __call__(self, argv: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(
            argv, self.returncode, self.stdout, self.stderr
        )


def make(
    tmp_path: Path,
    env: dict[str, str] | None = None,
    runner: FakeRunner | None = None,
    tool_present: bool = True,
) -> BuildSwitch:
    tool = tmp_path / "tap-branch"
    if tool_present:
        tool.touch()
    return BuildSwitch(
        env=env if env is not None else {"TAP_BUILD_REV": "3985116"},
        runner=runner or FakeRunner(),
        tool=tool,
        result_file=tmp_path / "last",
    )


# ── status ──────────────────────────────────────────────────────────────


def test_status_on_the_pinned_build(tmp_path: Path) -> None:
    result = make(tmp_path).status()
    assert result.ok
    assert result.message == "pinned 3985116"
    assert result.data == {
        "pinned_rev": "3985116",
        "branch": None,
        "branch_rev": None,
        "available": True,
        "last_result": None,
    }


def test_status_while_a_branch_runs(tmp_path: Path) -> None:
    env = {
        "TAP_BUILD_REV": "3985116",
        "TAP_BRANCH": "dev/foo",
        "TAP_BRANCH_REV": "ddc8d81",
    }
    result = make(tmp_path, env=env).status()
    assert result.message == "dev/foo @ ddc8d81 (pinned 3985116)"
    assert result.data is not None
    assert result.data["branch"] == "dev/foo"
    assert result.data["branch_rev"] == "ddc8d81"


def test_status_off_the_rig(tmp_path: Path) -> None:
    """A checkout run by hand has no build rev and no tap-branch."""
    result = make(tmp_path, env={}, tool_present=False).status()
    assert result.ok
    assert result.message == "development checkout"
    assert result.data is not None
    assert result.data["pinned_rev"] is None
    assert result.data["available"] is False


def test_status_reports_the_last_detached_switch(tmp_path: Path) -> None:
    last = {
        "target": "dev/foo",
        "rev": "ddc8d81",
        "ok": False,
        "reverted": True,
        "message": "Switch to dev/foo failed; back on the pinned build.",
        "log": "Traceback ...",
        "finished": "2026-12-07T14:56:22-06:00",
    }
    switch = make(tmp_path)
    (tmp_path / "last").write_text(json.dumps(last))
    result = switch.status()
    assert result.data is not None
    assert result.data["last_result"] == last


def test_status_ignores_an_unreadable_result_file(tmp_path: Path) -> None:
    switch = make(tmp_path)
    (tmp_path / "last").write_text("{not json")
    result = switch.status()
    assert result.data is not None
    assert result.data["last_result"] is None


# ── branches ────────────────────────────────────────────────────────────


def test_branches_lists_every_branch_from_tap_branch(tmp_path: Path) -> None:
    runner = FakeRunner(stdout="dev/foo aaaa\nmain bbbb\nfeat/x cccc\n")
    result = make(tmp_path, runner=runner).branches()
    assert runner.calls == [[*SUDO, "--list"]]
    assert result.ok
    assert result.data == {
        "branches": [
            {"name": "dev/foo", "rev": "aaaa"},
            {"name": "main", "rev": "bbbb"},
            {"name": "feat/x", "rev": "cccc"},
        ]
    }
    assert result.message == "3 branches"


def test_branches_reports_tap_branch_failing(tmp_path: Path) -> None:
    runner = FakeRunner(
        stderr="Can't reach the source repository (https://example/repo).\n",
        returncode=1,
    )
    result = make(tmp_path, runner=runner).branches()
    assert not result.ok
    assert result.message == "Can't reach the source repository (https://example/repo)."


def test_branches_off_the_rig(tmp_path: Path) -> None:
    runner = FakeRunner()
    result = make(tmp_path, runner=runner, tool_present=False).branches()
    assert not result.ok
    assert "not available" in result.message
    assert runner.calls == []


def test_branches_reports_a_timeout(tmp_path: Path) -> None:
    runner = FakeRunner()
    runner.raises = subprocess.TimeoutExpired(cmd="tap-branch", timeout=60)
    result = make(tmp_path, runner=runner).branches()
    assert not result.ok
    assert "timed out" in result.message


# ── switch / pinned ─────────────────────────────────────────────────────


def test_switch_starts_a_detached_switch(tmp_path: Path) -> None:
    runner = FakeRunner(stdout="Switching to branch dev/foo in the background; ...\n")
    result = make(tmp_path, runner=runner).switch("dev/foo")
    assert runner.calls == [[*SUDO, "--detach", "dev/foo"]]
    assert result.ok
    assert result.message.startswith("Switching to branch dev/foo")


def test_switch_reports_a_refusal(tmp_path: Path) -> None:
    runner = FakeRunner(
        stderr="A job is printing. Not restarting tapd; cancel it or wait.\n",
        returncode=1,
    )
    result = make(tmp_path, runner=runner).switch("dev/foo")
    assert not result.ok
    assert result.message.startswith("A job is printing")


@pytest.mark.parametrize("name", ["", "-x", "--force", "a b", "dev/50%", "a..b"])
def test_switch_refuses_a_bad_name_without_running_anything(
    tmp_path: Path, name: str
) -> None:
    runner = FakeRunner()
    result = make(tmp_path, runner=runner).switch(name)
    assert not result.ok
    assert result.message == f"Not a valid branch name: {name!r}"
    assert runner.calls == []


def test_pinned_starts_a_detached_switch_back(tmp_path: Path) -> None:
    runner = FakeRunner(stdout="Switching to the pinned build in the background\n")
    result = make(tmp_path, runner=runner).pinned()
    assert runner.calls == [[*SUDO, "--pinned", "--detach"]]
    assert result.ok


def test_switch_off_the_rig(tmp_path: Path) -> None:
    runner = FakeRunner()
    result = make(tmp_path, runner=runner, tool_present=False).switch("dev/foo")
    assert not result.ok
    assert "not available" in result.message
    assert runner.calls == []
