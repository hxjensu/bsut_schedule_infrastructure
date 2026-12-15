#!/usr/bin/env python3
"""Print indexed PDF words in one or more timetable group rows."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    parser.add_argument("pdf_file", help="Indexed PDF filename, for example mf.pdf")
    parser.add_argument("groups", nargs="+", help="Exact group labels printed in the PDF")
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--band-height", type=float, default=18.0)
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    doc = conn.execute("SELECT id FROM documents WHERE filename = ?", (args.pdf_file,)).fetchone()
    if not doc:
        parser.error(f"PDF is not indexed: {args.pdf_file}")
    doc_id = doc[0]
    words = conn.execute(
        "SELECT x0, y0, text FROM words WHERE document_id = ? AND page_number = ? ORDER BY y0, x0",
        (doc_id, args.page),
    ).fetchall()
    for group in args.groups:
        anchors = [(x0, y0) for x0, y0, text in words if text == group]
        if not anchors:
            print(f"\n{args.pdf_file} page {args.page}: {group}; NOT FOUND")
            continue

        grouped: dict[float, list[float]] = {}
        for x0, y0 in anchors:
            grouped.setdefault(round(y0, 1), []).append(x0)

        print(f"\n{args.pdf_file} page {args.page}: {group}; {len(anchors)} timetable columns")
        for band_y, xs in sorted(grouped.items()):
            print(f"\n=== group-row y={band_y:.1f} ===")
            for index, x0 in enumerate(xs, 1):
                column_words = [
                    (wx, wy, text) for wx, wy, text in words
                    if x0 <= wx < x0 + 185.0 and band_y <= wy < band_y + args.band_height
                ]
                lines: dict[float, list[str]] = {}
                for _x, y0, text in column_words:
                    lines.setdefault(round(y0, 1), []).append(text)
                print(f"column {index} (x={x0:.1f}..{x0 + 185.0:.1f})")
                for y0, tokens in sorted(lines.items()):
                    print(f"  {y0:6.1f}: {' '.join(tokens)}")

    conn.close()


if __name__ == "__main__":
    main()
