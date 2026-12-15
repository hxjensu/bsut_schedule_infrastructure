import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1] / "python" / "minio_init.py"


class MinioInitTests(unittest.TestCase):
    def execute(self, endpoint, result=None):
        environment = {
            "MINIO_ENDPOINT": endpoint,
            "MINIO_ACCESS_KEY": "access-key",
            "MINIO_SECRET_KEY": "secret-key",
        }
        with patch.dict(os.environ, environment, clear=True), patch(
            "subprocess.run", return_value=result or SimpleNamespace(returncode=0)
        ) as command:
            runpy.run_path(str(SCRIPT))
        return command.call_args_list

    def test_preserves_http_and_configures_private_buckets(self):
        calls = self.execute("http://storage.example:9000")
        self.assertEqual(len(calls), 8)
        self.assertEqual(calls[0].args[0], ["mc", "mb", "--ignore-existing", "local/excel-files"])
        self.assertEqual(calls[1].args[0], ["mc", "anonymous", "set", "none", "local/excel-files"])
        self.assertEqual(
            calls[0].kwargs["env"]["MC_HOST_local"],
            "http://access-key:secret-key@storage.example:9000",
        )

    def test_preserves_https(self):
        calls = self.execute("https://storage.example:9443")
        self.assertEqual(
            calls[0].kwargs["env"]["MC_HOST_local"],
            "https://access-key:secret-key@storage.example:9443",
        )

    def test_command_failure_reports_generic_error(self):
        with self.assertRaisesRegex(SystemExit, "^Private bucket initialization failed$"):
            self.execute("http://storage.example:9000", SimpleNamespace(returncode=1))

    def test_invalid_endpoint_is_rejected(self):
        for endpoint in ("ftp://storage.example:9000", "storage.example:9000", "https://",
                         "https://user:password@storage.example:9000", "https://storage.example/path",
                         "https://storage.example/?redirect=other", "https://storage.example/#fragment",
                         "https://storage.example:0", "https://storage.example:99999",
                         "https://[invalid"):
            with self.subTest(endpoint=endpoint):
                with self.assertRaisesRegex(SystemExit, "^Invalid MinIO endpoint$"):
                    self.execute(endpoint)

    def test_special_credentials_use_private_temporary_config_and_cleanup(self):
        observed = []

        def run_command(args, env, capture_output):
            folder = Path(env["MC_CONFIG_DIR"])
            config = folder / "config.json"
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("MC_HOST_local", env)
            self.assertNotIn("MC_CONFIG_ENV_FILE", env)
            self.assertEqual(json.loads(config.read_text())["aliases"]["local"], {
                "url": "https://storage.example:9443", "accessKey": "access+key",
                "secretKey": "secret@key:with/slash", "api": "S3v4", "path": "auto",
            })
            self.assertNotIn("access+key", str(args))
            self.assertNotIn("secret@key:with/slash", str(args))
            observed.append(folder)
            return SimpleNamespace(returncode=0)

        environment = {
            "MINIO_ENDPOINT": "https://storage.example:9443", "MINIO_ACCESS_KEY": "access+key",
            "MINIO_SECRET_KEY": "secret@key:with/slash", "MC_CONFIG_ENV_FILE": "/unused",
        }
        with patch.dict(os.environ, environment, clear=True), patch("subprocess.run", side_effect=run_command):
            runpy.run_path(str(SCRIPT))
        self.assertEqual(len(observed), 8)
        self.assertFalse(observed[0].exists())

    def test_special_credentials_config_is_removed_on_failure(self):
        observed = []

        def fail_command(args, env, capture_output):
            observed.append(Path(env["MC_CONFIG_DIR"]))
            return SimpleNamespace(returncode=1)

        environment = {
            "MINIO_ENDPOINT": "https://storage.example:9443", "MINIO_ACCESS_KEY": "access+key",
            "MINIO_SECRET_KEY": "secret@key:with/slash",
        }
        with patch.dict(os.environ, environment, clear=True), patch("subprocess.run", side_effect=fail_command):
            with self.assertRaisesRegex(SystemExit, "^Private bucket initialization failed$"):
                runpy.run_path(str(SCRIPT))
        self.assertEqual(len(observed), 1)
        self.assertFalse(observed[0].exists())

    def test_special_credentials_preserve_existing_certificate_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            certificates = Path(folder) / "certs"
            certificates.mkdir()

            def run_command(args, env, capture_output):
                self.assertEqual((Path(env["MC_CONFIG_DIR"]) / "certs").resolve(), certificates)
                return SimpleNamespace(returncode=0)

            environment = {
                "MINIO_ENDPOINT": "https://storage.example:9443", "MINIO_ACCESS_KEY": "access+key",
                "MINIO_SECRET_KEY": "secret-key", "MC_CONFIG_DIR": folder,
            }
            with patch.dict(os.environ, environment, clear=True), patch("subprocess.run", side_effect=run_command):
                runpy.run_path(str(SCRIPT))
            self.assertTrue(certificates.is_dir())

    def test_sigterm_removes_temporary_config(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / "mc"
            marker = Path(folder) / "marker"
            executable.write_text('#!/bin/sh\nprintf "%s" "$MC_CONFIG_DIR" > "$TEST_MARKER"\nexec sleep 60\n')
            executable.chmod(0o700)
            environment = os.environ.copy()
            environment.update({
                "PATH": folder + os.pathsep + environment.get("PATH", ""),
                "TEST_MARKER": str(marker), "DISCOVERY_ENABLED": "0",
                "MINIO_ENDPOINT": "http://storage.example:9000", "MINIO_ACCESS_KEY": "access+key",
                "MINIO_SECRET_KEY": "secret@key:with/slash",
            })
            process = subprocess.Popen([sys.executable, str(SCRIPT)], env=environment,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = time.monotonic() + 5
                while not marker.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(marker.exists())
                config_dir = Path(marker.read_text())
                self.assertTrue((config_dir / "config.json").exists())
                process.send_signal(signal.SIGTERM)
                process.wait(timeout=5)
                self.assertNotEqual(process.returncode, 0)
                self.assertFalse(config_dir.exists())
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

    def test_discovery_registers_and_stops(self):
        stop = Mock()
        discovery = SimpleNamespace(
            endpoint=Mock(return_value="http://127.0.0.1:9000"),
            start_registration=Mock(return_value=stop),
            wait_for=Mock(),
        )
        environment = {
            "DISCOVERY_ENABLED": "1",
            "MINIO_ACCESS_KEY": "test-key",
            "MINIO_SECRET_KEY": "test-secret",
        }
        with patch.dict(os.environ, environment, clear=True), patch.dict(
            sys.modules, {"discovery": discovery}
        ), patch("subprocess.run", return_value=SimpleNamespace(returncode=0)) as command:
            runpy.run_path(str(SCRIPT))
        discovery.wait_for.assert_called_once_with("minio")
        discovery.endpoint.assert_called_once_with("minio")
        stop.set.assert_called_once_with()
        self.assertEqual(len(command.call_args_list), 8)


if __name__ == "__main__":
    unittest.main()
