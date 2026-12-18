import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'bin/persist-release-images.py'
spec = importlib.util.spec_from_file_location('persist_release_images', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PersistReleaseImagesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / '.env.local'
        self.path.write_text('SECRET=unchanged\nAPI_IMAGE=old\nWEB_IMAGE=old\n')
        self.path.chmod(0o600)
        self.sha = 'a' * 40

    def test_success_updates_only_selected_image_and_preserves_permissions(self):
        image = 'hxjensu/bsut-schedule-api:sha-' + self.sha
        module.persist(self.path, module.selections('api', {'API_IMAGE': image}))
        self.assertEqual(self.path.read_text(), f'SECRET=unchanged\nAPI_IMAGE={image}\nWEB_IMAGE=old\n')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_duplicates_fail_without_modification(self):
        self.path.write_text('API_IMAGE=one\nAPI_IMAGE=two\n')
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            module.persist(self.path, {'API_IMAGE': 'hxjensu/bsut-schedule-api:sha-' + self.sha})
        self.assertEqual(self.path.read_bytes(), before)

    def test_partial_or_inconsistent_infrastructure_fails(self):
        with self.assertRaisesRegex(ValueError, 'supplied together'):
            module.selections('infrastructure', {'IMAGE_TAG': 'sha-' + self.sha})
        env = {key: repo + ':sha-' + self.sha for key, repo in module.INFRASTRUCTURE.items()}
        env['IMAGE_TAG'] = 'sha-' + 'b' * 40
        with self.assertRaisesRegex(ValueError, 'must match'):
            module.selections('infrastructure', env)

    def test_symlink_rejected(self):
        other = Path(self.temp.name) / 'link'
        other.symlink_to(self.path)
        with self.assertRaisesRegex(ValueError, 'regular file'):
            module.persist(other, {'API_IMAGE': 'hxjensu/bsut-schedule-api:sha-' + self.sha})

    def test_no_infrastructure_overrides_does_not_modify_file(self):
        before = self.path.read_bytes()
        module.persist(self.path, module.selections('infrastructure', {}))
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
