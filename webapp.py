from __future__ import annotations

from app.compat import (
    build_spreadsheet_payload,
    classify_illinois_qualifiers,
    classify_standard,
    fetch_swimmer_detail,
    fetch_swimmer_summaries,
    spreadsheet_cell_payload,
    spreadsheet_cut_rows,
)
from app.factory import build_parser, create_app, main

__all__ = [
    "build_parser",
    "build_spreadsheet_payload",
    "classify_illinois_qualifiers",
    "classify_standard",
    "create_app",
    "fetch_swimmer_detail",
    "fetch_swimmer_summaries",
    "main",
    "spreadsheet_cell_payload",
    "spreadsheet_cut_rows",
]


if __name__ == "__main__":
    raise SystemExit(main())
