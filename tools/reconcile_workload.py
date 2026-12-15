#!/usr/bin/env python3
"""Compare human-reviewed PDF timetable observations with a live workload export.

This intentionally reports candidates only. Layout-sensitive source interpretation
and any mutation of the admin workload remain human-reviewed steps.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import unicodedata
from pathlib import Path


ACTIVITY_PATTERNS = {
    "lecture": re.compile(r"лек|lecture|(?:^|[;,\s])л\.(?=$|[;,\s])", re.I),
    "practical": re.compile(r"п\.?з\.?|pз|pz|практич|семинар|practical", re.I),
    "lab": re.compile(r"лаборатор|лаб|л\.?р\.?|laborat|\blab\b", re.I),
    "coursework": re.compile(r"курсовая\s+работа|(?:^|[\s;,])к\.?р\.?(?=$|[\s;,])", re.I),
    "course_project": re.compile(r"курсовой\s+проект|(?:^|[\s;,])к\.?п\.?(?=$|[\s;,])", re.I),
}


def norm(value: str | None) -> str:
    value = unicodedata.normalize("NFKC", value or "").casefold().replace("ё", "е")
    return re.sub(r"[^0-9a-zа-я]+", "", value)


def source_group_to_load(group: str) -> list[str]:
    """Convert cohort suffixes such as -31/-41 to the admin's -3/-4 label."""
    mapped = [re.sub(r"-(\d)(\d)$", r"-\1", part.strip())
              for part in group.split(",") if part.strip()]
    return list(dict.fromkeys(mapped))


def activities(marker: str | None) -> set[str]:
    value = marker or ""
    return {kind for kind, pattern in ACTIVITY_PATTERNS.items() if pattern.search(value)}


def matching_rows(rows: list[dict], subject: str) -> list[dict]:
    """Match exact titles and titles clipped by the admin table's display width."""
    needle = norm(subject)
    exact = [row for row in rows if norm(row["subject"]) == needle]
    if exact:
        return exact
    # The workload table clips titles around 50 characters, in the middle of words.
    # Keep this permissive match scoped to one group and expose it as a candidate.
    return [row for row in rows if min(len(needle), len(norm(row["subject"]))) >= 20
            and (needle.startswith(norm(row["subject"])) or norm(row["subject"]).startswith(needle))]


def group_rows_for(rows: list[dict], group: str) -> list[dict]:
    """Include requirements attached to a shared stream containing this group."""
    target = norm(group)
    result = []
    for row in rows:
        members = [row.get("group", "")]
        members.extend((row.get("stream") or "").split(","))
        if any(norm(member) == target for member in members):
            result.append(row)
    return result


def load_snapshot(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    # Browser evaluate file output currently wraps its JSON result in one JSON string.
    if isinstance(data, str):
        data = json.loads(data)
    rows = data.get("rows", data if isinstance(data, list) else [])
    unique = {}
    for row in rows:
        if row.get("requirement_id"):
            unique[str(row["requirement_id"])] = row
    return list(unique.values())


def reconcile(db: Path, snapshot: Path) -> dict:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    observations = conn.execute(
        "SELECT * FROM observations ORDER BY source_file, source_page, group_code, id"
    ).fetchall()
    conn.close()
    loads = load_snapshot(snapshot)
    findings = []
    for obs in observations:
        source_group = obs["group_code"]
        group_alias = re.search(r"(?:^|\n)Canonical group:\s*([^\n;.]+)", obs["notes"] or "", re.I)
        load_groups = source_group_to_load(group_alias.group(1).strip() if group_alias else source_group)
        load_group = ", ".join(load_groups)
        subject = obs["subject_text"] or obs["normalized_subject"] or ""
        subject_variants = [x for x in (obs["subject_text"], obs["normalized_subject"]) if x]
        correction = re.search(r"This is\s+(.+?), not\s+[^.]+\.", obs["notes"] or "", re.I)
        if correction:
            subject = correction.group(1).strip()
            subject_variants.append(subject)
            if norm(subject) == "mathematics":
                subject_variants.append("Математика")
        expected = activities(obs["activity_marker"])
        if not expected and re.search(r"\bexisting\b.{0,60}\blaboratory\b", obs["notes"] or "", re.I):
            expected = {"lab"}
        if not load_groups:
            status = "manual-group-mapping"
            candidates = []
            present = []
        else:
            group_candidates = []
            group_present = []
            for group in load_groups:
                group_rows = group_rows_for(loads, group)
                found = list({str(row["requirement_id"]): row for variant in subject_variants
                              for row in matching_rows(group_rows, variant)}.values())
                group_candidates.append(found)
                group_present.append({kind for row in found for kind in activities(row["activity"])})
            candidates = list({str(row["requirement_id"]): row for rows in group_candidates for row in rows}.values())
            present = sorted(set.intersection(*group_present) if group_present else set())
            missing_subject_group = any(not rows for rows in group_candidates)
            if not expected:
                status = "manual-activity-mapping"
            elif not candidates or missing_subject_group:
                status = "candidate-missing-subject"
            elif not expected.issubset(present):
                status = "candidate-missing-activity"
            else:
                status = "matched"
        findings.append({
            "observation_id": obs["id"], "source": f"{obs['source_file']}:{obs['source_page']}",
            "group_source": source_group, "group_load": load_group, "subject": subject,
            "marker": obs["activity_marker"], "expected": sorted(expected),
            "present": present, "status": status, "confidence": obs["confidence"],
            "requirement_ids": sorted({str(r["requirement_id"]) for r in candidates}),
        })
    return {"observation_count": len(observations), "requirement_count": len(loads), "findings": findings}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("reports/timetable_source_index.sqlite"))
    parser.add_argument("--snapshot", type=Path, default=Path("reports/live-workload-snapshot.json"))
    parser.add_argument("--output", type=Path, default=Path("reports/workload-reconciliation-candidates.json"))
    args = parser.parse_args()
    result = reconcile(args.db, args.snapshot)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    from collections import Counter
    counts = Counter(x["status"] for x in result["findings"])
    print(json.dumps({"observations": result["observation_count"], "requirements": result["requirement_count"], "statuses": counts}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
