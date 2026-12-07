"""Which build the rig runs, and switching it to a branch and back (#329).

On a rig, cb1-autopipette's ``tap-branch`` runs tapd and the kiosk from a
branch of this repo instead of the pinned build, or goes back to the pinned
build. This module is the daemon's side of that:

- **What runs.** It reads the environment cb1-autopipette gives tapd:
  ``TAP_BUILD_REV`` (the pinned commit, always set on a rig), plus
  ``TAP_BRANCH`` and ``TAP_BRANCH_REV`` while a branch runs.
- **Listing and switching.** It runs ``tap-branch`` through sudo:
  ``--list``, ``--detach <branch>`` and ``--pinned --detach``. The rig's
  sudoers rule (cb1-autopipette#129) allows exactly those, without a
  password, to the user tapd runs as.
- **Detached.** A detached switch runs as its own systemd unit, since it
  restarts tapd. It writes its outcome to ``/run/tap-branch/last``, which
  ``status`` reports, so a client can show a failed switch once it
  reconnects.

Off a rig (a checkout run by hand), there is no build rev and no
``tap-branch``: ``status`` says so, and the other calls refuse.

**Developer mode (#330).** Listing and switching to a branch are developer
features, refused unless developer mode is on. The mode is a file in tapd's
state dir, so it survives restarts, reboots and branch switches; ``status``
reports it. Going back to pinned is never gated, so nobody is stuck on a
development build. This hides the features from lab users; it isn't a lock.

Both paths are absolute: tapd's PATH on a rig holds only Nix store paths.
Neither the kiosk nor tapd filters branches; the kiosk offers only ``dev/``
ones (its own restriction, like hiding ``legacy/`` protocols).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from tricca_autopipette.daemon.service import CommandResult

SUDO = Path("/usr/bin/sudo")
TAP_BRANCH = Path("/usr/local/bin/tap-branch")
RESULT_FILE = Path("/run/tap-branch/last")
#: Present while developer mode is on. ``/var/lib/autopipette`` is tapd's
#: working dir on a rig, owned by the user tapd runs as.
DEVELOPER_MODE_FILE = Path("/var/lib/autopipette/developer_mode")

#: Seconds to wait for ``tap-branch``. ``--list`` gives up on the network
#: after 30 s itself; a detached switch returns once its unit has started.
TIMEOUT = 60

#: The names ``tap-branch`` and the sudoers rule accept: git's rules plus a
#: plain character set, never starting with "-". Checked here as well, so a
#: bad name gets a clear message instead of sudo's password prompt error.
_BRANCH_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a command, capturing text output, with :data:`TIMEOUT`.

    Args:
        argv: The command and its arguments.

    Returns:
        The finished process.
    """
    return subprocess.run(
        argv, capture_output=True, text=True, timeout=TIMEOUT, check=False
    )


def valid_branch_name(name: str) -> bool:
    """Return whether ``tap-branch`` would accept ``name``.

    Args:
        name: A branch name.

    Returns:
        True for a name made of letters, digits and ``._/-``, starting with
        a letter or digit, with no ``..``, no ``//`` and no trailing ``/``,
        ``.`` or ``.lock`` (the git rules such a name can still break).
    """
    return (
        _BRANCH_NAME.fullmatch(name) is not None
        and ".." not in name
        and "//" not in name
        and "/." not in name
        and not name.endswith(("/", ".", ".lock"))
    )


class BuildSwitch:
    """Reports the running build and drives ``tap-branch``."""

    def __init__(
        self,
        env: Mapping[str, str] | None = None,
        runner: Runner = _run,
        tool: Path = TAP_BRANCH,
        result_file: Path = RESULT_FILE,
        mode_file: Path = DEVELOPER_MODE_FILE,
    ) -> None:
        """Initialize the switch.

        Args:
            env: Where to read ``TAP_BUILD_REV``/``TAP_BRANCH``/
                ``TAP_BRANCH_REV``; the process environment by default.
            runner: Runs one command; replaced in tests.
            tool: The ``tap-branch`` command. Its absence means "not a rig".
            result_file: Where a detached switch records its outcome.
            mode_file: Present while developer mode is on.
        """
        self._env = os.environ if env is None else env
        self._run = runner
        self._tool = tool
        self._result_file = result_file
        self._mode_file = mode_file

    def status(self) -> CommandResult:
        """Report which build runs and the last detached switch's outcome.

        Returns:
            ``ok=True``, with a one-line summary in ``message`` ("pinned
            3985116", "dev/foo @ ddc8d81 (pinned 3985116)", or "development
            checkout" off a rig) and ``data`` holding ``pinned_rev``,
            ``branch``, ``branch_rev`` (each None when unset), ``available``
            (whether this machine can switch), ``last_result`` (the
            result file's JSON, or None) and ``developer_mode``.
        """
        pinned = self._env.get("TAP_BUILD_REV") or None
        branch = self._env.get("TAP_BRANCH") or None
        branch_rev = self._env.get("TAP_BRANCH_REV") or None
        if branch:
            summary = f"{branch} @ {branch_rev or '?'} (pinned {pinned or '?'})"
        elif pinned:
            summary = f"pinned {pinned}"
        else:
            summary = "development checkout"
        return CommandResult(
            ok=True,
            message=summary,
            data={
                "pinned_rev": pinned,
                "branch": branch,
                "branch_rev": branch_rev,
                "available": self._tool.exists(),
                "last_result": self._last_result(),
                "developer_mode": self.developer_mode,
            },
        )

    @property
    def developer_mode(self) -> bool:
        """Whether developer mode is on."""
        return self._mode_file.exists()

    def set_developer_mode(self, on: bool) -> CommandResult:
        """Turn developer mode on or off; it stays so until changed.

        Args:
            on: True to turn it on.

        Returns:
            ``ok=True`` with "Developer mode on", "Already in developer
            mode" or "Developer mode off", or ``ok=False`` if the state
            file can't be written.
        """
        if on and self.developer_mode:
            return CommandResult(ok=True, message="Already in developer mode")
        try:
            if on:
                self._mode_file.touch()
            else:
                self._mode_file.unlink(missing_ok=True)
        except OSError as exc:
            return CommandResult(
                ok=False, message=f"Couldn't save developer mode: {exc}"
            )
        return CommandResult(
            ok=True, message="Developer mode on" if on else "Developer mode off"
        )

    def _developer_refusal(self) -> CommandResult | None:
        """Refuse a developer feature while developer mode is off.

        Returns:
            ``ok=False`` with ``data={"reason": "developer_mode_off"}``, or
            None while developer mode is on.
        """
        if self.developer_mode:
            return None
        return CommandResult(
            ok=False,
            message="Developer mode is off.",
            data={"reason": "developer_mode_off"},
        )

    def branches(self) -> CommandResult:
        """List the source repository's branches, as ``tap-branch --list``.

        Returns:
            ``ok=True`` with ``data["branches"]``, a list of
            ``{"name", "rev"}`` (full hashes, unfiltered), or ``ok=False``
            with ``tap-branch``'s reason, or the developer-mode refusal.
        """
        refusal = self._developer_refusal()
        if refusal is not None:
            return refusal
        result = self._tap_branch("--list")
        if not result.ok:
            return result
        branches: list[dict[str, str]] = []
        for line in result.message.splitlines():
            name, _, rev = line.partition(" ")
            if name and rev:
                branches.append({"name": name, "rev": rev})
        return CommandResult(
            ok=True,
            message=f"{len(branches)} branches",
            data={"branches": branches},
        )

    def switch(self, branch: str) -> CommandResult:
        """Start a detached switch to ``branch``.

        Args:
            branch: The branch name.

        Returns:
            ``ok=True`` once the switch has started (its outcome lands in
            ``status``'s ``last_result``), or ``ok=False`` with the reason:
            developer mode off, a bad name, a running job, another switch
            still running.
        """
        refusal = self._developer_refusal()
        if refusal is not None:
            return refusal
        if not valid_branch_name(branch):
            return CommandResult(
                ok=False, message=f"Not a valid branch name: {branch!r}"
            )
        return self._tap_branch("--detach", branch)

    def pinned(self) -> CommandResult:
        """Start a detached switch back to the pinned build.

        Not gated by developer mode: the way back is always open.

        Returns:
            As :meth:`switch`.
        """
        return self._tap_branch("--pinned", "--detach")

    def _tap_branch(self, *args: str) -> CommandResult:
        """Run ``sudo -n tap-branch <args>``.

        Args:
            *args: ``tap-branch``'s arguments.

        Returns:
            ``ok=True`` with its standard output in ``message``, or
            ``ok=False`` with its error output, or why it couldn't run.
        """
        if not self._tool.exists():
            return CommandResult(
                ok=False,
                message=f"Branch switching is not available here (no {self._tool}).",
            )
        argv = [str(SUDO), "-n", str(TAP_BRANCH), *args]
        try:
            proc = self._run(argv)
        except subprocess.TimeoutExpired:
            return CommandResult(
                ok=False, message=f"tap-branch timed out after {TIMEOUT} s."
            )
        except OSError as exc:
            return CommandResult(ok=False, message=f"Couldn't run tap-branch: {exc}")
        if proc.returncode != 0:
            reason = proc.stderr.strip() or proc.stdout.strip()
            return CommandResult(
                ok=False, message=reason or f"tap-branch failed ({proc.returncode})."
            )
        return CommandResult(ok=True, message=proc.stdout.strip())

    def _last_result(self) -> dict[str, Any] | None:
        """Read the last detached switch's outcome.

        Returns:
            The result file's JSON object, or None if there is none or it
            can't be read.
        """
        try:
            data = json.loads(self._result_file.read_text())
        except OSError, ValueError:
            return None
        return cast("dict[str, Any]", data) if isinstance(data, dict) else None
