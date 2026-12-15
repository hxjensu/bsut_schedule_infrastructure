"""Initialize private buckets through discovery without exposing credentials in argv."""
from contextlib import ExitStack
import json
import os
import signal
import stat
import subprocess
import tempfile
from urllib.parse import quote, urlsplit


def terminate(_signum, _frame):
    raise SystemExit("Private bucket initialization interrupted")


def load_secret(environment, key):
    file_key = f"{key}_FILE"
    path = environment.get(file_key)
    if path is None:
        return
    if not os.path.isabs(path):
        raise SystemExit(f"{file_key} must be an absolute path")
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise SystemExit(f"{file_key} must refer to a regular non-symlink file")
        if metadata.st_mode & 0o022:
            raise SystemExit(f"{file_key} permissions allow writes by group or others")
        if metadata.st_size > 65_536:
            raise SystemExit(f"{file_key} is too large")
        with os.fdopen(descriptor, "rb") as secret_file:
            raw_value = secret_file.read(65_537)
        if len(raw_value) > 65_536:
            raise SystemExit(f"{file_key} is too large")
        try:
            value = raw_value.removesuffix(b"\n").removesuffix(b"\r").decode("utf-8")
        except UnicodeDecodeError:
            raise SystemExit(f"{file_key} must contain UTF-8 text") from None
    except OSError as error:
        raise SystemExit(f"Unable to read {file_key}: {type(error).__name__}") from None
    if not value or "\0" in value:
        raise SystemExit(f"{file_key} is empty or contains a NUL byte")
    environment[key] = value
    environment.pop(file_key, None)


stop = None
if os.environ.get("DISCOVERY_ENABLED") == "1":
    from discovery import endpoint, start_registration, wait_for
    wait_for("minio")
    stop = start_registration(lambda: True)
try:
    try:
        address = urlsplit(endpoint("minio") if os.environ.get("DISCOVERY_ENABLED") == "1"
                           else os.environ.get("MINIO_ENDPOINT", "http://minio:9000"))
        valid = (address.scheme in ("http", "https") and address.hostname
                 and address.username is None and address.password is None
                 and address.path in ("", "/") and not address.query and not address.fragment
                 and (address.port is None or 1 <= address.port <= 65535))
    except ValueError:
        valid = False
    if not valid:
        raise SystemExit("Invalid MinIO endpoint")
    environment = os.environ.copy()
    load_secret(environment, "MINIO_ACCESS_KEY")
    load_secret(environment, "MINIO_SECRET_KEY")
    access_key = environment["MINIO_ACCESS_KEY"]
    secret_key = environment["MINIO_SECRET_KEY"]
    with ExitStack() as resources:
        if quote(access_key, safe="") == access_key and quote(secret_key, safe="") == secret_key:
            environment["MC_HOST_local"] = f"{address.scheme}://{access_key}:{secret_key}@{address.netloc}"
        else:
            previous_handler = signal.signal(signal.SIGTERM, terminate)
            resources.callback(signal.signal, signal.SIGTERM, previous_handler)
            folder = resources.enter_context(tempfile.TemporaryDirectory(prefix="minio-init-", dir="/dev/shm"))
            config_path = os.path.join(folder, "config.json")
            descriptor = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w") as config:
                json.dump({"version": "10", "aliases": {"local": {
                    "url": f"{address.scheme}://{address.netloc}", "accessKey": access_key,
                    "secretKey": secret_key, "api": "S3v4", "path": "auto"
                }}}, config)
            previous_config = os.path.abspath(os.path.expanduser(environment.get("MC_CONFIG_DIR", "~/.mc")))
            certificates = os.path.join(previous_config, "certs")
            if os.path.isdir(certificates):
                os.symlink(certificates, os.path.join(folder, "certs"))
            environment["MC_CONFIG_DIR"] = folder
            environment.pop("MC_HOST_local", None)
            environment.pop("MC_CONFIG_ENV_FILE", None)
        for key, default in (("MINIO_BUCKET", "excel-files"), ("MEDIA_QUARANTINE_BUCKET", "media-quarantine"),
                             ("MEDIA_CLEAN_BUCKET", "media-clean"), ("NOTICE_EXPORT_BUCKET", "milk-schedule-notices")):
            target = "local/" + environment.get(key, default)
            for args in (["mb", "--ignore-existing", target], ["anonymous", "set", "none", target]):
                result = subprocess.run(["mc", *args], env=environment, capture_output=True)
                if result.returncode:
                    raise SystemExit("Private bucket initialization failed")
    print("Private storage buckets ready")
finally:
    if stop:
        stop.set()
