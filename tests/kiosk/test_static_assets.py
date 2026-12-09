"""The kiosk's shared visual assets (issue #293, with #279).

The CB1s have only the fonts their image installs, so a symbol the bundled
font lacks shows as an empty box (#279's lock icon). The kiosk ships its
own font and draws icons as inline SVG, and these tests keep it that way.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from autopipette_kiosk import main as kiosk_main

STATIC = Path(kiosk_main.__file__).parent / "static"

# Arrows, technical symbols, geometric shapes, dingbats and emoji: none of
# them are in the bundled Latin font. Box drawing (U+2500-257F) is allowed,
# since the JS uses it only in comment rules.
GLYPH = re.compile(
    r"[\u2190-\u21ff\u2300-\u23ff\u25a0-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]"
)


def test_no_font_dependent_symbols_in_markup_or_scripts() -> None:
    files = [STATIC / "index.html", *sorted(STATIC.glob("*.js"))]
    found = [
        f"{path.name}:{n}: {line.strip()}"
        for path in files
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if GLYPH.search(line)
    ]
    assert found == []


def test_font_logo_and_license_are_served(kiosk_client: TestClient) -> None:
    for name in (
        "atkinson-hyperlegible-latin-400-normal.woff2",
        "atkinson-hyperlegible-latin-700-normal.woff2",
        "atkinson-hyperlegible-OFL.txt",
        "tricca-logo.png",
    ):
        assert kiosk_client.get(f"/static/{name}").status_code == 200, name


def test_page_uses_the_logo_as_its_icon() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<link rel="icon" href="/static/tricca-logo.png"' in html
    assert "<title>Tricca AutoPipette</title>" in html


def test_no_native_dialogs_in_scripts() -> None:
    # A browser dialog in a kiosk with no window manager (#290): confirms
    # are in the page (App.confirmTap), results on the notice line.
    dialog = re.compile(r"\b(?:window\.)?(?:alert|confirm|prompt)\s*\(")
    found = [
        f"{path.name}:{n}: {line.strip()}"
        for path in sorted(STATIC.glob("*.js"))
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if dialog.search(line) and not line.strip().startswith("//")
    ]
    assert found == []
