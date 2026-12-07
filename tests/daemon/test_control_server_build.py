"""The ``build.*`` control-plane methods (issue #329).

They route to the server's ``BuildSwitch``; ``tests/daemon/test_build_switch.py``
covers what it does. These pin the routing and the run-lock on switching.
"""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from tricca_autopipette.daemon.build_switch import BuildSwitch
from tricca_autopipette.daemon.control_requests import ControlRequests
from tricca_autopipette.daemon.control_server import ControlServer
from tricca_autopipette.daemon.service import AutoPipetteService, RunStatus

REQ = ControlRequests()


def server_with(
    service: AutoPipetteService, tmp_path: Path, stdout: str = ""
) -> tuple[ControlServer, list[list[str]]]:
    calls: list[list[str]] = []

    def runner(argv: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    tool = tmp_path / "tap-branch"
    tool.touch()
    (tmp_path / "developer_mode").touch()
    build = BuildSwitch(
        env={"TAP_BUILD_REV": "3985116"},
        runner=runner,
        tool=tool,
        result_file=tmp_path / "last",
        mode_file=tmp_path / "developer_mode",
    )
    return ControlServer(service, build=build), calls


def call(server: ControlServer, request: dict[str, object]) -> dict[str, object]:
    return asyncio.run(server._call(request["method"], request.get("params") or {}))  # type: ignore[arg-type]


def test_build_status(service: AutoPipetteService, tmp_path: Path) -> None:
    server, _ = server_with(service, tmp_path)
    result = call(server, REQ.build_status())
    assert result["ok"] is True
    assert result["message"] == "pinned 3985116"


def test_build_branches(service: AutoPipetteService, tmp_path: Path) -> None:
    server, calls = server_with(service, tmp_path, stdout="dev/foo aaaa\n")
    result = call(server, REQ.build_branches())
    assert result["data"] == {"branches": [{"name": "dev/foo", "rev": "aaaa"}]}
    assert calls[-1][-1] == "--list"


def test_build_switch(service: AutoPipetteService, tmp_path: Path) -> None:
    server, calls = server_with(service, tmp_path, stdout="Switching\n")
    result = call(server, REQ.build_switch("dev/foo"))
    assert result["ok"] is True
    assert calls[-1][-2:] == ["--detach", "dev/foo"]


def test_build_pinned(service: AutoPipetteService, tmp_path: Path) -> None:
    server, calls = server_with(service, tmp_path, stdout="Switching\n")
    result = call(server, REQ.build_pinned())
    assert result["ok"] is True
    assert calls[-1][-2:] == ["--pinned", "--detach"]


def test_switching_is_refused_while_a_protocol_runs(
    service: AutoPipetteService, tmp_path: Path
) -> None:
    """tap-branch refuses during a print too; this answers before it runs."""
    server, calls = server_with(service, tmp_path)
    service._current = RunStatus(status="running", filename="a.pipette")
    for request in (REQ.build_switch("dev/foo"), REQ.build_pinned()):
        result = call(server, request)
        assert result["ok"] is False
        assert result["data"] == {"reason": "run_active"}
    assert calls == []


def test_status_and_branches_still_answer_during_a_run(
    service: AutoPipetteService, tmp_path: Path
) -> None:
    server, _ = server_with(service, tmp_path, stdout="main bbbb\n")
    service._current = RunStatus(status="running", filename="a.pipette")
    assert call(server, REQ.build_status())["ok"] is True
    assert call(server, REQ.build_branches())["ok"] is True


def test_developer_mode_off_and_on(service: AutoPipetteService, tmp_path: Path) -> None:
    """#330: off hides the branch switch; on brings it back."""
    server, calls = server_with(service, tmp_path, stdout="dev/foo aaaa\n")
    assert call(server, REQ.developer_mode_off())["message"] == "Developer mode off"
    assert call(server, REQ.build_status())["data"]["developer_mode"] is False  # type: ignore[index]
    refused = call(server, REQ.build_branches())
    assert refused["data"] == {"reason": "developer_mode_off"}
    assert calls == []
    assert call(server, REQ.developer_mode_on())["message"] == "Developer mode on"
    assert call(server, REQ.build_branches())["ok"] is True
