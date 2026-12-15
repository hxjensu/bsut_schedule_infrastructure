import importlib.util
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "bin/check-private-config.py"
spec = importlib.util.spec_from_file_location("check_private_config", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class PrivateConfigTests(unittest.TestCase):
    def test_permissions_and_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = root / ".env.local"
            with self.assertRaises(ValueError):
                checker.check(root)
            env.write_text("SECRET=fixture\n")
            env.chmod(0o600)
            checker.check(root)
            env.chmod(0o644)
            with self.assertRaises(ValueError):
                checker.check(root)
            env.chmod(0o600)
            root.chmod(0o777)
            with self.assertRaises(ValueError):
                checker.check(root)
            root.chmod(0o700)
            env.unlink()
            env.symlink_to(os.devnull)
            with self.assertRaises(ValueError):
                checker.check(root)

    def test_nested_secret_parent_cannot_be_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = root / ".env.local"
            env.write_text("fixture\n")
            env.chmod(0o600)
            nested = root / "deploy/ops"
            nested.mkdir(parents=True)
            (root / "deploy").chmod(0o700)
            nested.chmod(0o700)
            secret = nested / ".env.local"
            secret.write_text("fixture\n")
            secret.chmod(0o600)
            checker.check(root)
            (root / "deploy").chmod(0o777)
            with self.assertRaises(ValueError):
                checker.check(root)

    def test_generated_secret_parent_cannot_be_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = root / ".env.local"
            env.write_text("fixture\n")
            env.chmod(0o600)
            generated = root / "deploy/generated"
            generated.mkdir(parents=True, mode=0o700)
            checker.check(root)
            generated.chmod(0o770)
            with self.assertRaisesRegex(ValueError, "deploy/generated must not be writable"):
                checker.check(root)

    def test_production_gate_requires_file_secret_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = root / ".env.local"
            env.write_text("SECRET=fixture\n")
            env.chmod(0o600)
            checker.check(root)
            with self.assertRaisesRegex(ValueError, "requires active root-owned file-secret mode"):
                checker.check(root, require_file_secrets=True)

    def test_backup_tree_rejects_group_or_world_access(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = root / ".env.local"
            env.write_text("fixture\n")
            env.chmod(0o600)
            backups = root / "backups"
            backups.mkdir(mode=0o700)
            backups.chmod(0o700)
            backup = backups / "local-copy"
            backup.mkdir(mode=0o700)
            backup.chmod(0o700)
            secret_copy = backup / ".env.local"
            secret_copy.write_text("fixture\n")
            secret_copy.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "files in backups must be regular"):
                checker.check(root)
            secret_copy.chmod(0o600)
            checker.check(root)

    def test_file_secret_directories_must_be_root_owned_and_non_replaceable(self):
        generated = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=1000, st_gid=1000)
        secrets = SimpleNamespace(st_mode=stat.S_IFDIR | 0o711, st_uid=0, st_gid=60000)
        with self.assertRaisesRegex(ValueError, "deploy/generated must be root-owned"):
            checker.validate_secret_directories(generated, secrets)

        generated = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0, st_gid=0)
        checker.validate_secret_directories(generated, secrets)

        secrets = SimpleNamespace(st_mode=stat.S_IFDIR | 0o710, st_uid=0, st_gid=60000)
        with self.assertRaisesRegex(ValueError, "deploy/generated/secrets must be root:GID"):
            checker.validate_secret_directories(generated, secrets)


if __name__ == "__main__":
    unittest.main()
