import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "refresh_signatures", ROOT / "deploy/bin/refresh-signatures.py"
)
refresh_signatures = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(refresh_signatures)


class RetiredClamavMirrorTests(unittest.TestCase):
    def test_rejects_retired_microsoft_clamav_path(self):
        self.assertTrue(
            refresh_signatures.is_retired_microsoft_clamav_mirror(
                "https://packages.microsoft.com/clamav"
            )
        )

    def test_rejects_subpaths_on_retired_microsoft_clamav_path(self):
        self.assertTrue(
            refresh_signatures.is_retired_microsoft_clamav_mirror(
                "https://PACKAGES.MICROSOFT.COM/clamav/archive"
            )
        )

    def test_allows_other_mirrors(self):
        self.assertFalse(
            refresh_signatures.is_retired_microsoft_clamav_mirror(
                "https://mirror.example.org/clamav"
            )
        )

    def test_does_not_match_microsoft_domain_suffix_lookalikes(self):
        self.assertFalse(
            refresh_signatures.is_retired_microsoft_clamav_mirror(
                "https://packages.microsoft.com.attacker.example/clamav"
            )
        )


if __name__ == "__main__":
    unittest.main()
