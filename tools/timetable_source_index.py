#!/usr/bin/env python3
"""Build/search a local SQLite index of the supplied timetable PDFs.

The source timetables are layout-heavy PDFs. This stores both page text and
word-level bounding boxes so later checks can use column positions as well as
text. It deliberately does not automate workload creation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from defusedxml import ElementTree as ET
from pathlib import Path


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY,
  filename TEXT NOT NULL UNIQUE,
  sha256 TEXT NOT NULL,
  page_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pages (
  document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page_number INTEGER NOT NULL,
  page_text TEXT NOT NULL,
  PRIMARY KEY (document_id, page_number)
);
CREATE TABLE IF NOT EXISTS words (
  document_id INTEGER NOT NULL,
  page_number INTEGER NOT NULL,
  word_number INTEGER NOT NULL,
  x0 REAL NOT NULL,
  y0 REAL NOT NULL,
  x1 REAL NOT NULL,
  y1 REAL NOT NULL,
  text TEXT NOT NULL,
  FOREIGN KEY (document_id, page_number)
    REFERENCES pages(document_id, page_number) ON DELETE CASCADE,
  PRIMARY KEY (document_id, page_number, word_number)
);
CREATE INDEX IF NOT EXISTS idx_words_text ON words(text);
CREATE TABLE IF NOT EXISTS observations (
  id INTEGER PRIMARY KEY,
  source_file TEXT NOT NULL,
  source_page INTEGER NOT NULL,
  weekday TEXT,
  teacher TEXT,
  group_code TEXT NOT NULL,
  room TEXT,
  activity_marker TEXT,
  subject_text TEXT,
  normalized_subject TEXT,
  confidence TEXT NOT NULL DEFAULT 'needs-review',
  notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_observations_group ON observations(group_code);
CREATE INDEX IF NOT EXISTS idx_observations_teacher ON observations(teacher);
CREATE UNIQUE INDEX IF NOT EXISTS uq_observation ON observations
  (source_file, source_page, weekday, teacher, group_code, activity_marker, subject_text);
"""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf(path: Path) -> list[list[tuple[float, float, float, float, str]]]:
    proc = subprocess.run(
        ["pdftotext", "-bbox-layout", "-enc", "UTF-8", str(path), "-"],
        check=True, capture_output=True, text=True,
    )
    return extract_bbox_pages(proc.stdout)


def extract_bbox_pages(xml_text: str) -> list[list[tuple[float, float, float, float, str]]]:
    # FineReader-produced PDFs can place XML-invalid control bytes in the
    # document title metadata; those bytes are not part of page content.
    xml_text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", xml_text)
    root = ET.fromstring(xml_text, forbid_dtd=True)
    pages = []
    for page in root.iter():
        if page.tag.rsplit("}", 1)[-1] != "page":
            continue
        page_words = []
        for word in page.iter():
            if word.tag.rsplit("}", 1)[-1] != "word" or word.text is None:
                continue
            a = word.attrib
            page_words.append((float(a["xMin"]), float(a["yMin"]),
                               float(a["xMax"]), float(a["yMax"]), word.text))
        pages.append(page_words)
    return pages


def build(pdf_dir: Path, db_path: Path) -> dict[str, int]:
    pdfs = sorted(pdf_dir.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(f"No PDF files found in {pdf_dir}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    total_pages = total_words = 0
    with conn:
        for pdf in pdfs:
            pages = extract_pdf(pdf)
            digest = sha256(pdf)
            conn.execute("DELETE FROM documents WHERE filename = ?", (pdf.name,))
            cur = conn.execute(
                "INSERT INTO documents(filename, sha256, page_count) VALUES (?, ?, ?)",
                (pdf.name, digest, len(pages)),
            )
            doc_id = cur.lastrowid
            for page_no, words in enumerate(pages, 1):
                page_text = " ".join(w[4] for w in words)
                conn.execute("INSERT INTO pages VALUES (?, ?, ?)",
                             (doc_id, page_no, page_text))
                conn.executemany(
                    "INSERT INTO words VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    ((doc_id, page_no, i, *word)
                     for i, word in enumerate(words, 1)),
                )
                total_words += len(words)
            total_pages += len(pages)
    conn.close()
    return {"pdfs": len(pdfs), "pages": total_pages, "words": total_words}


def search(db_path: Path, terms: list[str], limit: int) -> list[dict[str, object]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT d.filename, p.page_number, p.page_text "
        "FROM pages p JOIN documents d ON d.id = p.document_id ORDER BY d.filename, p.page_number"
    )
    needles = [x.casefold() for x in terms]
    results = []
    for row in rows:
        haystack = row["page_text"].casefold()
        if all(n in haystack for n in needles):
            results.append({"file": row["filename"], "page": row["page_number"],
                            "text": row["page_text"][:1800]})
            if len(results) >= limit:
                break
    conn.close()
    return results


def record_observation(args: argparse.Namespace) -> dict[str, object]:
    conn = sqlite3.connect(args.db)
    known = conn.execute(
        "SELECT 1 FROM documents WHERE filename = ? AND ? <= page_count",
        (args.file, args.page),
    ).fetchone()
    if not known:
        conn.close()
        raise SystemExit(f"Source not indexed or page out of range: {args.file} page {args.page}")
    values = (args.file, args.page, args.weekday, args.teacher, args.group,
              args.room, args.activity, args.subject, args.normalized_subject,
              args.confidence, args.notes)
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO observations "
            "(source_file, source_page, weekday, teacher, group_code, room, "
            "activity_marker, subject_text, normalized_subject, confidence, notes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values,
        )
    conn.close()
    return {"stored": True, "source": f"{args.file}:{args.page}",
            "group": args.group, "activity": args.activity,
            "subject": args.normalized_subject or args.subject}


def list_observations(args: argparse.Namespace) -> list[dict[str, object]]:
    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    query = "SELECT * FROM observations"
    params: list[str] = []
    filters = []
    if args.group:
        filters.append("group_code = ?")
        params.append(args.group)
    if args.teacher:
        filters.append("teacher LIKE ?")
        params.append(f"%{args.teacher}%")
    if filters:
        query += " WHERE " + " AND ".join(filters)
    query += " ORDER BY group_code, weekday, source_file, source_page"
    result = [dict(row) for row in conn.execute(query, params)]
    conn.close()
    return result


def locate(db_path: Path, term: str, filename: str | None, limit: int) -> list[dict[str, object]]:
    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT d.filename, w.page_number, w.x0, w.y0, w.x1, w.y1, w.text "
        "FROM words w JOIN documents d ON d.id = w.document_id "
        "WHERE (? IS NULL OR d.filename = ?) ORDER BY d.filename, w.page_number, w.y0, w.x0",
        (filename, filename),
    )
    needle = term.casefold()
    matches = []
    for row in rows:
        if needle in row[6].casefold():
            matches.append({"file": row[0], "page": row[1], "x": round(row[2], 2),
                            "y": round(row[3], 2), "text": row[6]})
            if len(matches) >= limit:
                break
    conn.close()
    return matches


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_build = sub.add_parser("build", help="index every PDF in a directory")
    p_build.add_argument("pdf_dir", type=Path)
    p_build.add_argument("db", type=Path)
    p_search = sub.add_parser("search", help="search page text case-insensitively")
    p_search.add_argument("db", type=Path)
    p_search.add_argument("terms", nargs="+")
    p_search.add_argument("--limit", type=int, default=20)
    p_record = sub.add_parser("record", help="store a human-reviewed timetable observation")
    p_record.add_argument("db", type=Path)
    p_record.add_argument("--file", required=True)
    p_record.add_argument("--page", type=int, required=True)
    p_record.add_argument("--group", required=True)
    p_record.add_argument("--weekday")
    p_record.add_argument("--teacher")
    p_record.add_argument("--room")
    p_record.add_argument("--activity")
    p_record.add_argument("--subject")
    p_record.add_argument("--normalized-subject")
    p_record.add_argument("--confidence", choices=("high", "medium", "needs-review"), default="needs-review")
    p_record.add_argument("--notes")
    p_list = sub.add_parser("observations", help="list human-reviewed observations")
    p_list.add_argument("db", type=Path)
    p_list.add_argument("--group")
    p_list.add_argument("--teacher")
    p_locate = sub.add_parser("locate", help="find words and PDF coordinates")
    p_locate.add_argument("db", type=Path)
    p_locate.add_argument("term")
    p_locate.add_argument("--file")
    p_locate.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()
    try:
        if args.command == "build":
            result = build(args.pdf_dir, args.db)
        elif args.command == "search":
            result = search(args.db, args.terms, args.limit)
        elif args.command == "record":
            result = record_observation(args)
        elif args.command == "observations":
            result = list_observations(args)
        else:
            result = locate(args.db, args.term, args.file, args.limit)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, subprocess.CalledProcessError, sqlite3.Error, ET.ParseError) as exc:
        print(f"timetable source index: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
