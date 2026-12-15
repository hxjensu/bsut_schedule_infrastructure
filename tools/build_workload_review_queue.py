#!/usr/bin/env python3
"""Prioritize timetable PDFs for manual workload cross-checking.

This creates a review queue, not workload records. It extracts likely group
labels from indexed page text, excludes В-prefixed cohorts per project rules,
and annotates each source with how many reviewed observations it already has
and whether the live workload snapshot has rows for the detected groups.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path


GROUP_RE = re.compile(r"(?<![А-Яа-яA-Za-z0-9])И?[А-ЯЁ]{1,5}м?-\d{1,2}(?!\d)", re.I)


def norm_group(value: str) -> str:
    value = value.strip().casefold().replace("ё", "е")
    # Department timetable cohort labels use -11/-21/-31/-41; the admin
    # workload labels abbreviate those to -1/-2/-3/-4.
    return re.sub(r"-(\d)(?:1|2|3|4)$", r"-\1", value)


def load_snapshot(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, str):
        data = json.loads(data)
    return data.get("rows", data if isinstance(data, list) else [])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("reports/timetable_source_index.sqlite"))
    parser.add_argument("--snapshot", type=Path, default=Path("reports/live-workload-snapshot.json"))
    parser.add_argument("--reconciliation", type=Path,
                        default=Path("reports/workload-reconciliation-candidates.json"))
    parser.add_argument("--output", type=Path, default=Path("reports/workload-review-queue.json"))
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    docs = conn.execute(
        "SELECT d.filename,d.page_count,GROUP_CONCAT(p.page_text,' ') "
        "FROM documents d JOIN pages p ON p.document_id=d.id "
        "GROUP BY d.id ORDER BY d.filename"
    ).fetchall()
    counts = dict(conn.execute("SELECT source_file,COUNT(*) FROM observations GROUP BY source_file"))
    conn.close()

    loads = load_snapshot(args.snapshot)
    reconciliation = json.loads(args.reconciliation.read_text(encoding="utf-8")) \
        if args.reconciliation.exists() else {"findings": []}
    unresolved_by_source: dict[str, list[dict]] = {}
    for finding in reconciliation.get("findings", []):
        if finding.get("status") == "matched":
            continue
        source_file = (finding.get("source") or "").split(":", 1)[0]
        if source_file:
            unresolved_by_source.setdefault(source_file, []).append({
                "observation_id": finding.get("observation_id"),
                "group": finding.get("group_source"),
                "subject": finding.get("subject"),
                "activity": finding.get("marker"),
                "status": finding.get("status"),
            })
    covered = set()
    for row in loads:
        covered.add(norm_group(row.get("group") or ""))
        covered.update(norm_group(x)
                       for x in (row.get("stream") or "").split(","))
    # A reviewed and matched observation can document source spelling variants
    # (for example, a duplicated letter in the official group code).
    covered.update(norm_group(finding.get("group_source") or "")
                   for finding in reconciliation.get("findings", [])
                   if finding.get("status") == "matched")

    queue = []
    for filename, pages, text in docs:
        groups = sorted({g.upper().replace("Ё", "Е") for g in GROUP_RE.findall(text)
                         if not g.upper().startswith("В")})
        if not groups:
            continue
        known = [g for g in groups if norm_group(g) in covered]
        # Group presence alone does not prove the department's subjects and
        # activities were entered. Keep unresolved crosswalks visible even
        # after any workload row has made the group appear covered.
        current = bool(re.search(r"2026\s*[/–-]\s*2027|2026\s*[-/]\s*2027", text))
        unresolved = unresolved_by_source.get(filename, [])
        uncovered = [g for g in groups if norm_group(g) not in covered]
        reviewed = counts.get(filename, 0)
        queue.append({
            "source_file": filename,
            "pages": pages,
            "active_2026_27": current,
            "reviewed_observations": reviewed,
            "detected_non_v_groups": groups,
            "groups_with_workload_or_stream": known,
            "groups_without_workload_match": uncovered,
            "unresolved_observations": unresolved,
            "priority": "high" if current and (not reviewed or unresolved or uncovered) else
                        "medium" if current else "historical_or_unspecified",
        })
    queue.sort(key=lambda x: (x["priority"] != "high", -len(x["unresolved_observations"]),
                              x["reviewed_observations"],
                              -len(x["groups_without_workload_match"]), x["source_file"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "sources": len(queue),
        "high_priority_sources": sum(x["priority"] == "high" for x in queue),
        "uncovered_group_mentions": sum(len(x["groups_without_workload_match"]) for x in queue),
        "unresolved_observations": sum(len(x["unresolved_observations"]) for x in queue),
        "output": str(args.output),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
