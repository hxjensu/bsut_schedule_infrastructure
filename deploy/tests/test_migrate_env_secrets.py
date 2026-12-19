import importlib.util
from copy import deepcopy
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "bin/migrate-env-secrets.py"
spec = importlib.util.spec_from_file_location("migrate_env_secrets", SCRIPT)
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class SecretMigrationTests(unittest.TestCase):
    def test_rollback_names_preserve_relative_paths_without_collisions(self):
        names = [migration.backup_filename(path) for path in migration.ENV_FILES]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(
            names,
            [
                ".env",
                ".env.local",
                "deploy__ops__.env.local",
                "deploy__generated__compose.env",
            ],
        )

    def test_compose_secret_overlay_is_least_privilege_and_complete(self):
        config = {
            "services": {},
            "secrets": {
                name: {"file": str(migration.ROOT / "deploy/generated/secrets" / filename)}
                for name, filename in migration.SECRET_SOURCE_FILES.items()
            },
        }
        for service_name, secret_names in migration.EXPECTED_SECRET_MOUNTS.items():
            environment = {}
            for name in secret_names:
                env_name = migration.SECRET_ENV_KEYS.get(name)
                if env_name and not (service_name == "redis" and name == "redis_password"):
                    environment[f"{env_name}_FILE"] = f"/run/secrets/{name}"
            config["services"][service_name] = {
                "secrets": sorted(secret_names),
                "environment": environment,
            }
        config["services"]["redis"]["command"] = ["redis-server", "/run/secrets/redis_config"]
        config["services"]["redis"]["healthcheck"] = {
            "test": ["CMD-SHELL", "cat /run/secrets/redis_password"]
        }
        config["services"]["scheduler"] = {"environment": {}}

        migration.validate_secret_compose_config(config)

        # MinIO clears image-provided *_FILE fallback variables in the base
        # Compose file; empty placeholders are not active secret references.
        empty_file_placeholders = deepcopy(config)
        empty_file_placeholders["services"]["minio"]["environment"].update({
            "MINIO_ACCESS_KEY_FILE": "",
            "MINIO_SECRET_KEY_FILE": "",
            "MINIO_KMS_SECRET_KEY_FILE": "",
            "MINIO_CONFIG_ENV_FILE": "",
        })
        migration.validate_secret_compose_config(empty_file_placeholders)

        unexpected_file_reference = deepcopy(config)
        unexpected_file_reference["services"]["minio"]["environment"][
            "MINIO_CONFIG_ENV_FILE"
        ] = "/run/secrets/unknown"
        with self.assertRaisesRegex(RuntimeError, "file-secret environment"):
            migration.validate_secret_compose_config(unexpected_file_reference)

        missing_mount = deepcopy(config)
        missing_mount["services"]["ops_console"]["secrets"].remove("ops_console_password")
        with self.assertRaisesRegex(RuntimeError, "mounts.*incomplete"):
            migration.validate_secret_compose_config(missing_mount)

        unexpected_mount = deepcopy(config)
        unexpected_mount["services"]["scheduler"]["secrets"] = ["jwt_secret"]
        with self.assertRaisesRegex(RuntimeError, "unexpectedly mounts"):
            migration.validate_secret_compose_config(unexpected_mount)

        bad_path = deepcopy(config)
        bad_path["services"]["api_geteway"]["environment"]["JWT_SECRET_FILE"] = "/tmp/jwt"
        with self.assertRaisesRegex(RuntimeError, "file-secret mapping"):
            migration.validate_secret_compose_config(bad_path)

        missing_reader = deepcopy(config)
        missing_reader["services"]["redis"]["healthcheck"] = {"test": ["CMD", "redis-cli", "ping"]}
        with self.assertRaisesRegex(RuntimeError, "does not consume"):
            migration.validate_secret_compose_config(missing_reader)


if __name__ == "__main__":
    unittest.main()
