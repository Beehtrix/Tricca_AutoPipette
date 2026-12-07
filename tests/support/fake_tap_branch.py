"""A fake `tap-branch` for the build-switch tests (issue #329).

`BuildSwitch` runs cb1-autopipette's `tap-branch` through sudo on a rig.
This stands in for it: it records each command and answers with whatever
output a test sets, and `build()` gives a `BuildSwitch` wired to it. Tests
that need a real `ControlServer` monkeypatch `control_server.BuildSwitch`
with `FakeTapBranch.build`, so the server's default switch is this one.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from tricca_autopipette.daemon.build_switch import BuildSwitch


class FakeTapBranch:
    """Records `tap-branch` calls and answers with set output."""

    def __init__(self, tmp_path: Path) -> None:
        """Create the fake, with its files under ``tmp_path``.

        Args:
            tmp_path: A scratch directory.
        """
        self.calls: list[list[str]] = []
        self.stdout = ""
        self.stderr = ""
        self.returncode = 0
        self.env = {"TAP_BUILD_REV": "3985116"}
        self.result_file = tmp_path / "last"
        self.tool = tmp_path / "tap-branch"
        self.tool.touch()
        # Developer mode (#330) starts on, so the branch switch answers.
        self.mode_file = tmp_path / "developer_mode"
        self.mode_file.touch()

    def run(self, argv: list[str]) -> subprocess.CompletedProcess[str]:
        """Record ``argv`` and answer with the set output.

        Args:
            argv: The command that would run.

        Returns:
            A finished process with the set output and exit code.
        """
        self.calls.append(argv)
        return subprocess.CompletedProcess(
            argv, self.returncode, self.stdout, self.stderr
        )

    def build(self) -> BuildSwitch:
        """Return a `BuildSwitch` that runs this fake.

        Returns:
            The switch.
        """
        return BuildSwitch(
            env=self.env,
            runner=self.run,
            tool=self.tool,
            result_file=self.result_file,
            mode_file=self.mode_file,
        )
