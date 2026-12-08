"""``tap`` must not load daemon-side code at startup (issue #327).

``tap`` is a thin client of tapd's control socket. On a CB1 the daemon side
(service, domain layer, pydantic models) added about 2 s to every start.
Runs in a fresh interpreter, since this test process has imported all of it.
"""

from __future__ import annotations

import subprocess
import sys

FORBIDDEN = (
    "tricca_autopipette.daemon.control_server",
    "tricca_autopipette.daemon.service",
    "tricca_autopipette.daemon.build_switch",
    "tricca_autopipette.daemon.moonraker_state",
    "tricca_autopipette.core.autopipette",
    "tricca_autopipette.core.pipette_models",
    "tricca_autopipette.core.volume_converter",
    "pydantic",
)


def test_tap_entry_point_imports_no_daemon_side_modules() -> None:
    code = (
        "import sys, tricca_autopipette.cli.main\n"
        f"print([m for m in {FORBIDDEN!r} if m in sys.modules])"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.strip()

    assert out == "[]"
