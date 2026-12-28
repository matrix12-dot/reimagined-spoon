from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class IdCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name == "id" and value:
                self.ids.append(value)


def test_frontend_script_references_existing_unique_html_ids() -> None:
    parser = IdCollector()
    parser.feed((ROOT / "static" / "index.html").read_text(encoding="utf-8"))
    ids = set(parser.ids)
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    selectors = re.findall(r'querySelector\("#([A-Za-z0-9_-]+)"\)', script)

    assert len(parser.ids) == len(ids), "HTML element IDs must be unique"
    assert set(selectors) <= ids
