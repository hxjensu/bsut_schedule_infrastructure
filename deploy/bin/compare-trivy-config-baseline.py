#!/usr/bin/env python3
"""Fail on new or escalated Trivy configuration findings while retaining an explicit baseline."""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import json
import pathlib
import sys


SEVERITIES = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def load(path: pathlib.Path) -> dict:
    try:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as stream:
            return json.load(stream)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read valid JSON from {path}: {error.__class__.__name__}") from None


def baseline_entries(data: dict, today: dt.date) -> collections.Counter:
    if data.get("schema_version") != 1 or data.get("scanner_version") != "0.77.0":
        raise ValueError("unsupported or malformed config baseline")
    expires = dt.date.fromisoformat(data.get("expires", ""))
    if today > expires:
        raise ValueError(f"config baseline expired on {expires.isoformat()}")
    entries = collections.Counter()
    findings = data.get("findings")
    if not isinstance(findings, list):
        raise ValueError("config baseline findings must be a list")
    for item in findings:
        if not isinstance(item, dict):
            raise ValueError("config baseline finding must be an object")
        rule, path, severity, count = (
            item.get("rule_id"), item.get("path"), item.get("severity"), item.get("count")
        )
        if (not isinstance(rule, str) or not rule or not isinstance(path, str) or not path
                or severity not in {"HIGH", "CRITICAL"} or not isinstance(count, int) or count < 1
                or not all(isinstance(item.get(k), str) and item[k].strip()
                           for k in ("rationale", "risk", "remediation", "owner"))):
            raise ValueError("config baseline needs an exact rule/path/severity/count and risk record")
        entries[(rule, path, severity)] += count
    return entries


def report_entries(data: dict) -> collections.Counter:
    if data.get("version") != "2.1.0" or not isinstance(data.get("runs"), list):
        raise ValueError("input is not a valid SARIF 2.1.0 report")
    entries = collections.Counter()
    for run in data["runs"]:
        driver = run.get("tool", {}).get("driver", {})
        rules = {x.get("id"): x for x in driver.get("rules", [])}
        for result in run.get("results", []):
            rule = result.get("ruleId")
            properties = rules.get(rule, {}).get("properties", {})
            tags = properties.get("tags") or []
            severity = next((tag.upper() for tag in tags
                             if isinstance(tag, str) and tag.upper() in SEVERITIES), None)
            try:
                score = float(properties.get("security-severity", 0) or 0)
            except (TypeError, ValueError):
                raise ValueError(f"invalid severity metadata for SARIF rule {rule!r}") from None
            if rule not in rules or (severity is None and score <= 0):
                raise ValueError(f"SARIF rule {rule!r} lacks usable severity metadata")
            score_severity = "CRITICAL" if score >= 9 else "HIGH" if score >= 7 else "MEDIUM" if score >= 4 else "LOW"
            if severity is None:
                severity = score_severity
            elif score and SEVERITIES[score_severity] > SEVERITIES[severity]:
                severity = score_severity
            locations = result.get("locations") or []
            location = (locations[0].get("physicalLocation", {}).get("artifactLocation", {}).get("uri")
                        if locations else None)
            if severity in {"HIGH", "CRITICAL"}:
                if not rule or not location:
                    raise ValueError("High/Critical SARIF result lacks rule ID or source path")
                entries[(rule, pathlib.PurePosixPath(location).as_posix(), severity)] += 1
    return entries


def compare(report: dict, baseline: dict, today: dt.date) -> list[tuple[str, str, str]]:
    expected = baseline_entries(baseline, today)
    actual = report_entries(report)
    return sorted(key for key, count in actual.items() if count > expected.get(key, 0))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=pathlib.Path)
    parser.add_argument("baseline", type=pathlib.Path)
    args = parser.parse_args()
    try:
        new = compare(load(args.report), load(args.baseline), dt.date.today())
    except (ValueError, TypeError) as error:
        print(f"Trivy config baseline check invalid: {error}", file=sys.stderr)
        return 2
    if new:
        print("New or escalated High/Critical Trivy config findings:", file=sys.stderr)
        for rule, path, severity in new:
            print(f"  {severity} {rule} {path}", file=sys.stderr)
        return 1
    print("Trivy config baseline check passed; existing findings remain recorded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
