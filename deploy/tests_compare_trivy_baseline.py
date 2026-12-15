import datetime as dt
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('compare_trivy_baseline', Path(__file__).parent / 'bin/compare-trivy-baseline.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

BASE = {
    'schema_version': 1,
    'image': 'example/app', 'source_commit': 'abc123',
    'expires_on': '2027-01-15',
    'entries': [{
        'vulnerability_id': 'CVE-2026-0001', 'package': 'libfoo', 'ecosystem': 'debian', 'severity': 'HIGH',
        'rationale': 'No fix reported.', 'risk': 'Potential vulnerable library.', 'remediation': 'Rebuild when vendor patch ships.',
        'expires_on': '2027-01-15'
    }]
}
REPORT = {'Metadata': {'ImageID': 'sha256:abc'}, 'Results': [{'Type': 'debian', 'Vulnerabilities': [
    {'VulnerabilityID': 'CVE-2026-0001', 'PkgName': 'libfoo', 'PkgType': 'debian', 'Severity': 'HIGH'},
]}]}

class BaselineComparatorTests(unittest.TestCase):
    def test_known_finding_passes(self):
        self.assertEqual(module.compare(REPORT, BASE, dt.date(2026, 12, 15), "example/app"), [])

    def test_new_cve_fails(self):
        report = {'Metadata': {}, 'Results': [{'Vulnerabilities': [
            {'VulnerabilityID': 'CVE-2026-0002', 'PkgName': 'libfoo', 'PkgType': 'debian', 'Severity': 'CRITICAL'}
        ]}]}
        self.assertEqual(len(module.compare(report, BASE, dt.date(2026, 12, 15), "example/app")), 1)

    def test_severity_increase_fails(self):
        report = {'Metadata': {}, 'Results': [{'Vulnerabilities': [
            {'VulnerabilityID': 'CVE-2026-0001', 'PkgName': 'libfoo', 'PkgType': 'debian', 'Severity': 'CRITICAL'}
        ]}]}
        self.assertIn('severity increased', module.compare(report, BASE, dt.date(2026, 12, 15), "example/app")[0]['reason'])

    def test_expired_exception_fails(self):
        base = {**BASE, 'entries': [{**BASE['entries'][0], 'expires_on': '2026-12-14'}]}
        with self.assertRaisesRegex(ValueError, 'Expired'):
            module.compare(REPORT, base, dt.date(2026, 12, 15), "example/app")

    def test_incomplete_baseline_fails(self):
        base = {**BASE, 'entries': [{**BASE['entries'][0], 'risk': ''}]}
        with self.assertRaisesRegex(ValueError, 'risk'):
            module.compare(REPORT, base, dt.date(2026, 12, 15), "example/app")

    def test_wrong_image_baseline_fails(self):
        with self.assertRaisesRegex(ValueError, "image mismatch"):
            module.compare(REPORT, BASE, dt.date(2026, 12, 15), "example/other")

    def test_expired_empty_baseline_fails(self):
        base = {**BASE, "entries": [], "expires_on": "2026-12-14"}
        with self.assertRaisesRegex(ValueError, "Expired baseline"):
            module.compare({"Metadata": {}, "Results": []}, base, dt.date(2026, 12, 15), "example/app")

if __name__ == '__main__':
    unittest.main()
