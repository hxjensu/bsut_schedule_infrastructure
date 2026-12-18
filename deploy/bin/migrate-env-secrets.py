#!/usr/bin/env python3
"""Move the effective Compose secrets to private, read-only secret files."""

import datetime as dt
import grp
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SECRET_GROUP = "milk-secrets"
SECRET_GID = 60000
SECRET_DIR = ROOT / "deploy/generated/secrets"
MARKER = "MILK_FILE_SECRETS=1"

SECRET_SOURCES = {
    "database_url": ("api_geteway", "DATABASE_URL"),
    "redis_url": ("api_geteway", "REDIS_URL"),
    "jwt_secret": ("api_geteway", "JWT_SECRET"),
    "minio_access_key": ("api_geteway", "MINIO_ACCESS_KEY"),
    "minio_secret_key": ("api_geteway", "MINIO_SECRET_KEY"),
    "postgres_password": ("db", "POSTGRES_PASSWORD"),
    "redis_password": ("redis", "REDIS_PASSWORD"),
    "minio_root_user": ("minio", "MINIO_ROOT_USER"),
    "minio_root_password": ("minio", "MINIO_ROOT_PASSWORD"),
    "secret_key_base": ("schedule_web", "SECRET_KEY_BASE"),
    "seed_admin_password": ("ops_console", "SEED_ADMIN_PASSWORD"),
    "ops_console_password": ("ops_console", "OPS_CONSOLE_PASSWORD"),
}

ENV_FILES = (
    ROOT / ".env",
    ROOT / ".env.local",
    ROOT / "deploy/ops/.env.local",
    ROOT / "deploy/generated/compose.env",
)
ENV_SECRET_KEYS = {
    "DATABASE_URL",
    "REDIS_URL",
    "JWT_SECRET",
    "MINIO_ACCESS_KEY",
    "MINIO_SECRET_KEY",
    "POSTGRES_PASSWORD",
    "REDIS_PASSWORD",
    "MINIO_ROOT_USER",
    "MINIO_ROOT_PASSWORD",
    "SECRET_KEY_BASE",
    "SEED_ADMIN_PASSWORD",
    "OPS_CONSOLE_PASSWORD",
}

# Keep the mounted set narrow per workload. This is checked against the
# fully-resolved Compose model immediately before the migration is accepted.
EXPECTED_SECRET_MOUNTS = {
    "api_geteway": {"database_url", "redis_url", "jwt_secret", "minio_access_key", "minio_secret_key"},
    "notice_export_worker": {"database_url", "redis_url", "jwt_secret", "minio_access_key", "minio_secret_key"},
    "outbox_relay": {"database_url", "redis_url", "jwt_secret", "minio_access_key", "minio_secret_key"},
    "media_sanitizer": {"database_url", "redis_url", "jwt_secret", "minio_access_key", "minio_secret_key"},
    "schedule_generation_worker": {"database_url", "redis_url", "jwt_secret", "minio_access_key", "minio_secret_key"},
    "schedule_web": {"secret_key_base", "redis_url"},
    "excel_processor": {"database_url", "redis_password", "minio_access_key", "minio_secret_key"},
    "ops_console": {
        "database_url", "redis_url", "jwt_secret", "seed_admin_password",
        "minio_access_key", "minio_secret_key", "ops_console_password",
    },
    "db": {"postgres_password"},
    "redis": {"redis_config", "redis_password"},
    "minio": {"minio_root_user", "minio_root_password"},
    "minio_init": {"minio_access_key", "minio_secret_key"},
}
SECRET_SOURCE_FILES = {name: name for name in (*SECRET_SOURCES, "redis_config")}
SECRET_SOURCE_FILES["redis_config"] = "redis.conf"
SECRET_ENV_KEYS = {
    "database_url": "DATABASE_URL",
    "redis_url": "REDIS_URL",
    "jwt_secret": "JWT_SECRET",
    "minio_access_key": "MINIO_ACCESS_KEY",
    "minio_secret_key": "MINIO_SECRET_KEY",
    "postgres_password": "POSTGRES_PASSWORD",
    "redis_password": "REDIS_PASSWORD",
    "minio_root_user": "MINIO_ROOT_USER",
    "minio_root_password": "MINIO_ROOT_PASSWORD",
    "secret_key_base": "SECRET_KEY_BASE",
    "seed_admin_password": "SEED_ADMIN_PASSWORD",
    "ops_console_password": "OPS_CONSOLE_PASSWORD",
}
EXPECTED_SECRET_RUNTIME_REFERENCES = {
    "redis": {"redis_config", "redis_password"},
}


def backup_filename(path):
    """Return a unique flat backup name derived from the repo-relative path."""
    return "__".join(path.relative_to(ROOT).parts)


def compose_config():
    command = [str(ROOT / "deploy/bin/compose.sh"), "--profile", "operations", "config", "--format", "json"]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError("Compose configuration could not be read; command output suppressed")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError("Compose returned invalid configuration; output suppressed") from None


def resolve_secrets(config):
    services = config.get("services", {})
    values = {}
    for name, (service_name, env_name) in SECRET_SOURCES.items():
        service = services.get(service_name)
        environment = service.get("environment", {}) if service else {}
        value = environment.get(env_name) if isinstance(environment, dict) else None
        if (
            not isinstance(value, str)
            or not value
            or len(value.encode("utf-8")) > 65_536
            or any(ord(char) < 0x20 or ord(char) == 0x7F for char in value)
        ):
            raise RuntimeError(f"Missing or unsupported secret source: {service_name}.{env_name}")
        values[name] = value
    return values


def validate_secret_compose_config(config):
    """Fail closed unless Compose mounts exactly the intended file secrets."""
    services = config.get("services", {})
    secrets = config.get("secrets", {})
    if not set(EXPECTED_SECRET_MOUNTS).issubset(services):
        raise RuntimeError("Compose is missing a service required by the file-secret overlay")
    if set(secrets) != set(SECRET_SOURCE_FILES):
        raise RuntimeError("Compose file-secret manifest does not match the expected secret set")

    for name, filename in SECRET_SOURCE_FILES.items():
        source = secrets.get(name, {}).get("file")
        expected_source = str(ROOT / "deploy/generated/secrets" / filename)
        if source != expected_source:
            raise RuntimeError("Compose file-secret source path is unexpected")

    for service_name, expected in EXPECTED_SECRET_MOUNTS.items():
        service = services[service_name]
        mounted = {
            item if isinstance(item, str) else item.get("source")
            for item in service.get("secrets", [])
        }
        if mounted != expected:
            raise RuntimeError(f"Compose secret mounts for {service_name} are incomplete or excessive")

        environment = service.get("environment", {})
        if not isinstance(environment, dict):
            raise RuntimeError(f"Compose environment for {service_name} is invalid")
        expected_file_keys = {
            f"{SECRET_ENV_KEYS[name]}_FILE"
            for name in expected
            if name in SECRET_ENV_KEYS and not (service_name == "redis" and name == "redis_password")
        }
        actual_file_keys = {
            key
            for key, value in environment.items()
            if key.endswith("_FILE") and value not in (None, "")
        }
        if actual_file_keys != expected_file_keys:
            raise RuntimeError(f"Compose file-secret environment for {service_name} is incomplete or excessive")
        for key, value in environment.items():
            if not key.endswith("_FILE") or value in (None, ""):
                continue
            secret_name = key[:-5].lower()
            if value != f"/run/secrets/{secret_name}" or secret_name not in mounted:
                raise RuntimeError(f"Compose file-secret mapping for {service_name}.{key} is invalid")

        command_text = json.dumps(
            {"command": service.get("command"), "healthcheck": service.get("healthcheck")},
            ensure_ascii=True,
        )
        referenced = set(re.findall(r"/run/secrets/([A-Za-z0-9._-]+)", command_text))
        if not referenced.issubset(mounted):
            raise RuntimeError(f"Compose command for {service_name} references an unmounted secret")
        required_references = EXPECTED_SECRET_RUNTIME_REFERENCES.get(service_name, set())
        if not required_references.issubset(referenced):
            raise RuntimeError(f"Compose command for {service_name} does not consume its required secret files")

    for service_name, service in services.items():
        if service_name in EXPECTED_SECRET_MOUNTS:
            continue
        if service.get("secrets") or any(
            key.endswith("_FILE") for key in (service.get("environment") or {})
        ):
            raise RuntimeError(f"Compose unexpectedly mounts secrets into {service_name}")


def ensure_private_inputs():
    # Reuse the checked-in permission verifier without importing another script.
    result = subprocess.run(
        [sys.executable, str(ROOT / "deploy/bin/check-private-config.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("Private env-file checks failed; check output locally with check-private-config.py")
    for name in ENV_FILES:
        if name.exists() and (not stat.S_ISREG(name.lstat().st_mode) or name.is_symlink()):
            raise RuntimeError(f"Refusing non-regular environment file: {name.relative_to(ROOT)}")


def secret_group_gid():
    try:
        group = grp.getgrnam(SECRET_GROUP)
    except KeyError:
        raise RuntimeError(
            f"Create the dedicated host group {SECRET_GROUP} with numeric GID {SECRET_GID} first"
        ) from None
    if group.gr_gid != SECRET_GID:
        raise RuntimeError(f"Host group {SECRET_GROUP} must have numeric GID {SECRET_GID}")
    primary_users = any(user.pw_gid == SECRET_GID for user in pwd.getpwall())
    if group.gr_mem or primary_users:
        raise RuntimeError(f"Host group {SECRET_GROUP} must not contain host users")
    return group.gr_gid


def invoking_identity():
    try:
        return int(os.environ.get("SUDO_UID", os.getuid())), int(os.environ.get("SUDO_GID", os.getgid()))
    except ValueError:
        raise RuntimeError("Invalid sudo caller identity") from None


def fsync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def copy_private_file(source, destination):
    source_fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    destination_fd = None
    destination_created = False
    copy_complete = False
    try:
        if not stat.S_ISREG(os.fstat(source_fd).st_mode):
            raise RuntimeError(f"Refusing non-regular environment file: {source.relative_to(ROOT)}")
        destination_fd = os.open(
            destination,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        destination_created = True
        with os.fdopen(source_fd, "rb") as source_stream:
            source_fd = None
            with os.fdopen(destination_fd, "wb") as destination_stream:
                destination_fd = None
                shutil.copyfileobj(source_stream, destination_stream)
                destination_stream.flush()
                os.fchmod(destination_stream.fileno(), 0o600)
                os.fsync(destination_stream.fileno())
        copy_complete = True
    finally:
        if source_fd is not None:
            os.close(source_fd)
        if destination_fd is not None:
            os.close(destination_fd)
        if destination_created and not copy_complete and destination.exists():
            destination.unlink()


def secure_generated_dir():
    generated = ROOT / "deploy/generated"
    if generated.is_symlink():
        raise RuntimeError("deploy/generated must not be a symlink")
    generated.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not generated.is_dir():
        raise RuntimeError("deploy/generated must be a directory")
    if stat.S_IMODE(generated.stat().st_mode) & 0o022:
        raise RuntimeError("deploy/generated must not be writable by group or others")
    # The file-secret directory is nested here. Prevent the checkout owner
    # from replacing the root-owned secret directory after migration.
    os.chown(generated, 0, 0)
    os.chmod(generated, 0o755)


def write_secret_files(values, gid):
    if SECRET_DIR.exists() or SECRET_DIR.is_symlink():
        raise RuntimeError("Secret directory already exists; refusing to overwrite or merge credentials")
    staging = Path(tempfile.mkdtemp(prefix=".secrets-stage-", dir=SECRET_DIR.parent))
    published = False

    def write_secret(path, value):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o400)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(value + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chown(path, 0, gid)
        os.chmod(path, 0o440)

    try:
        os.chown(staging, 0, 0)
        os.chmod(staging, 0o700)
        for name, value in values.items():
            write_secret(staging / name, value)

        escaped = values["redis_password"].replace("\\", "\\\\").replace('"', '\\"')
        redis_config = (
            'bind 0.0.0.0\nport 6379\nprotected-mode yes\n'
            f'requirepass "{escaped}"\ndir /data\nappendonly yes\nappendfsync everysec\n'
        )
        write_secret(staging / "redis.conf", redis_config.rstrip("\n"))

        # Publish only a complete manifest. The directory stays private while
        # each secret is written, then becomes group-readable in one transition.
        os.rename(staging, SECRET_DIR)
        published = True
        os.chown(SECRET_DIR, 0, gid)
        # Host users can traverse known secret paths for Compose metadata
        # checks, but cannot list or replace the directory entries. Only the
        # dedicated container group can read the 0440 secret files.
        os.chmod(SECRET_DIR, stat.S_IRWXU | stat.S_IXGRP | stat.S_IXOTH)
    except Exception:
        if published:
            shutil.rmtree(SECRET_DIR)
        elif staging.exists():
            shutil.rmtree(staging)
        raise


def rewrite_private_file(path, keys):
    if not path.exists():
        return
    original_stat = path.lstat()
    if not stat.S_ISREG(original_stat.st_mode):
        raise RuntimeError(f"Refusing non-regular environment file: {path.relative_to(ROOT)}")
    key_pattern = "|".join(re.escape(key) for key in sorted(keys, key=len, reverse=True))
    assignment = re.compile(rf"^\s*(?:export\s+)?(?:{key_pattern})\s*=.*(?:\r?\n)?$")
    source_fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(source_fd, "r", encoding="utf-8") as source_stream:
        original = source_stream.read()
    filtered = "".join(line for line in original.splitlines(keepends=True) if not assignment.match(line))
    if filtered == original:
        return
    temp = path.with_name(f".{path.name}.file-secrets.tmp")
    temp_created = False
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        temp_created = True
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(filtered)
            stream.flush()
            os.fchown(stream.fileno(), original_stat.st_uid, original_stat.st_gid)
            os.fchmod(stream.fileno(), 0o600)
            os.fsync(stream.fileno())
        os.replace(temp, path)
        fsync_directory(path.parent)
    finally:
        if temp_created and temp.exists():
            temp.unlink()


def restore_private_file(path, saved, owner):
    temp = path.with_name(f".{path.name}.file-secrets-restore.tmp")
    source_fd = os.open(saved, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    temp_created = False
    try:
        if not stat.S_ISREG(os.fstat(source_fd).st_mode):
            raise RuntimeError("Rollback copy is not a regular file; restore stopped")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        temp_created = True
        with os.fdopen(source_fd, "rb") as source_stream:
            source_fd = None
            with os.fdopen(fd, "wb") as target_stream:
                shutil.copyfileobj(source_stream, target_stream)
                target_stream.flush()
                os.fchown(target_stream.fileno(), owner[0], owner[1])
                os.fchmod(target_stream.fileno(), 0o600)
                os.fsync(target_stream.fileno())
        os.replace(temp, path)
        fsync_directory(path.parent)
    finally:
        if source_fd is not None:
            os.close(source_fd)
        if temp_created and temp.exists():
            temp.unlink()


def enable_file_mode():
    generated = ROOT / "deploy/generated"
    marker_file = generated / "compose.env"
    if marker_file.is_symlink() or (marker_file.exists() and not marker_file.is_file()):
        raise RuntimeError("deploy/generated/compose.env must be a regular file")
    existing = marker_file.read_text(encoding="utf-8") if marker_file.exists() else ""
    lines = [line for line in existing.splitlines() if line != MARKER]
    lines.extend([
        "DATABASE_URL=/run/secrets/database_url",
        "REDIS_URL=/run/secrets/redis_url",
        "JWT_SECRET=/run/secrets/jwt_secret",
        "MINIO_ACCESS_KEY=/run/secrets/minio_access_key",
        "MINIO_SECRET_KEY=/run/secrets/minio_secret_key",
        "POSTGRES_PASSWORD=/run/secrets/postgres_password",
        "REDIS_PASSWORD=/run/secrets/redis_password",
        "MINIO_ROOT_USER=/run/secrets/minio_root_user",
        "MINIO_ROOT_PASSWORD=/run/secrets/minio_root_password",
        "SECRET_KEY_BASE=/run/secrets/secret_key_base",
        "SEED_ADMIN_PASSWORD=/run/secrets/seed_admin_password",
        MARKER,
    ])
    temp = generated / ".compose.env.file-secrets.tmp"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    owner_uid, owner_gid = invoking_identity()
    os.chown(temp, owner_uid, owner_gid)
    os.chmod(temp, 0o600)
    os.replace(temp, marker_file)
    os.chown(marker_file, owner_uid, owner_gid)
    os.chmod(marker_file, 0o600)


def main():
    if os.geteuid() != 0:
        raise RuntimeError("Run this migration with sudo so secret files can be root-owned")
    marker_file = ROOT / "deploy/generated/compose.env"
    if marker_file.exists() and MARKER in marker_file.read_text(encoding="utf-8").splitlines():
        raise RuntimeError("File-secret mode is already enabled; do not run a second migration")
    ensure_private_inputs()
    gid = secret_group_gid()
    secure_generated_dir()
    values = resolve_secrets(compose_config())
    backup_dir = ROOT / "deploy/generated" / (".env-backup-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    backup_dir.mkdir(mode=0o700, parents=True)
    original_owners = {}
    for path in ENV_FILES:
        if path.exists():
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise RuntimeError(f"Refusing non-regular environment file: {path.relative_to(ROOT)}")
            original_owners[path] = (info.st_uid, info.st_gid)
            backup = backup_dir / backup_filename(path)
            copy_private_file(path, backup)

    secrets_published = False
    try:
        write_secret_files(values, gid)
        secrets_published = True
        for path in ENV_FILES:
            rewrite_private_file(path, ENV_SECRET_KEYS)
        enable_file_mode()
        private_check = subprocess.run(
            [sys.executable, str(ROOT / "deploy/bin/check-private-config.py")],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if private_check.returncode:
            raise RuntimeError("File-secret permission check failed; output suppressed")
        check = subprocess.run(
            [str(ROOT / "deploy/bin/compose.sh"), "--profile", "operations", "config", "--format", "json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if check.returncode:
            raise RuntimeError("File-secret Compose configuration check failed; output suppressed")
        configured = json.loads(check.stdout)
        validate_secret_compose_config(configured)
        raw_secret_names = {env_name for _service, env_name in SECRET_SOURCES.values()}
        for service in configured.get("services", {}).values():
            environment = service.get("environment", {})
            if not isinstance(environment, dict):
                continue
            if any(environment.get(name) not in (None, "") for name in raw_secret_names if name in environment):
                raise RuntimeError("A raw secret remains in a Compose service environment; output suppressed")
    except Exception:
        # Restore env files from the private rollback copy and disable the overlay.
        for path in ENV_FILES:
            backup_name = backup_filename(path)
            saved = backup_dir / backup_name
            if path in original_owners and saved.exists():
                restore_private_file(path, saved, original_owners[path])
            elif path not in original_owners and path == marker_file and path.exists():
                path.unlink()
                fsync_directory(path.parent)
        if secrets_published and (SECRET_DIR.exists() or SECRET_DIR.is_symlink()):
            shutil.rmtree(SECRET_DIR)
        raise

    print(f"File-secret mode prepared for {len(values)} secrets; values were not printed.")
    print(f"Private rollback copies: {backup_dir.relative_to(ROOT)}")
    print("No containers were started, stopped, or restarted. Review the deployment guide before rollout.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Secret migration stopped: {error}", file=sys.stderr)
        raise SystemExit(1) from None
