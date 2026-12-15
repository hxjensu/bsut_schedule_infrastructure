import datetime as dt
import importlib.util
import pathlib
import unittest


MODULE_PATH = pathlib.Path(__file__).with_name("bin") / "compare-trivy-config-baseline.py"
SPEC = importlib.util.spec_from_file_location("compare_trivy_config_baseline", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


BASELINE = {
    "schema_version": 1,
    "scanner_version": "0.77.0",
    "expires": "2027-01-15",
    "findings": [{
        "rule_id": "DS-0002", "path": "apps/frontend/Dockerfile", "severity": "HIGH", "count": 1,
        "rationale": "Retired legacy frontend; retained for review.",
        "risk": "An exposed root container increases compromise impact.",
        "remediation": "Remove the retired checkout or verify a non-root runtime.",
        "owner": "deployment maintainers",
    }],
}


def report(rule="DS-0002", path="apps/frontend/Dockerfile", severity="HIGH"):
    score = "9.0" if severity == "CRITICAL" else "8.0"
    return {
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"rules": [{"id": rule, "properties": {
                "security-severity": score, "tags": [severity],
            }}]}},
            "results": [{"ruleId": rule, "locations": [{"physicalLocation": {
                "artifactLocation": {"uri": path},
            }}]}],
        }],
    }


class TrivyConfigBaselineTests(unittest.TestCase):
    today = dt.date(2026, 12, 16)

    def test_exact_existing_high_finding_passes(self):
        self.assertEqual([], MODULE.compare(report(), BASELINE, self.today))

    def test_new_path_fails(self):
        self.assertEqual([("DS-0002", "deploy/edge/Dockerfile", "HIGH")],
                         MODULE.compare(report(path="deploy/edge/Dockerfile"), BASELINE, self.today))

    def test_new_critical_escalation_fails(self):
        self.assertEqual([("DS-0002", "apps/frontend/Dockerfile", "CRITICAL")],
                         MODULE.compare(report(severity="CRITICAL"), BASELINE, self.today))

    def test_duplicate_existing_finding_fails(self):
        duplicate = report()
        duplicate["runs"][0]["results"].append(duplicate["runs"][0]["results"][0])
        self.assertEqual([("DS-0002", "apps/frontend/Dockerfile", "HIGH")],
                         MODULE.compare(duplicate, BASELINE, self.today))

    def test_expired_baseline_fails_closed(self):
        expired = {**BASELINE, "expires": "2026-12-15"}
        with self.assertRaisesRegex(ValueError, "expired"):
            MODULE.compare(report(), expired, self.today)

    def test_missing_rule_severity_fails_closed(self):
        malformed = report()
        malformed["runs"][0]["tool"]["driver"]["rules"][0]["properties"] = {}
        with self.assertRaisesRegex(ValueError, "severity metadata"):
            MODULE.compare(malformed, BASELINE, self.today)


if __name__ == "__main__":
    unittest.main()
