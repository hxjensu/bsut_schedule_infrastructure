import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class PrepareDiscoverySecretModeTests(unittest.TestCase):
    def test_does_not_modify_file_secret_marker_or_directory(self):
        source = Path(__file__).resolve().parents[1] / 'bin/prepare-discovery.py'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / 'deploy/bin/prepare-discovery.py'
            target.parent.mkdir(parents=True)
            shutil.copyfile(source, target)
            generated = root / 'deploy/generated'
            generated.mkdir(mode=0o755)
            marker = generated / 'compose.env'
            marker.write_text('MILK_FILE_SECRETS=1\nDATABASE_URL=/run/secrets/database_url\n')
            marker.chmod(0o600)
            result = subprocess.run([sys.executable, str(target)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('refusing to overwrite', result.stderr)
            self.assertEqual(marker.read_text(), 'MILK_FILE_SECRETS=1\nDATABASE_URL=/run/secrets/database_url\n')
            self.assertEqual(generated.stat().st_mode & 0o777, 0o755)


if __name__ == '__main__':
    unittest.main()
