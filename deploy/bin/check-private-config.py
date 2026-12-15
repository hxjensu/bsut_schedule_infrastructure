#!/usr/bin/env python3
"""Reject deployment configuration files readable by other users."""
import argparse
import grp
import pwd
import stat
from pathlib import Path

FILE_SECRET_MARKER = "MILK_FILE_SECRETS=1"
FILE_SECRET_GID = 60000
FILE_SECRET_GROUP = "milk-secrets"
FILE_SECRET_NAMES = {
    "database_url", "redis_url", "jwt_secret", "minio_access_key", "minio_secret_key",
    "postgres_password", "redis_password", "minio_root_user", "minio_root_password",
    "secret_key_base", "seed_admin_password", "ops_console_password", "redis.conf",
}


def validate_secret_directories(generated_info, secrets_info):
    if (
        not stat.S_ISDIR(generated_info.st_mode)
        or generated_info.st_uid != 0
        or stat.S_IMODE(generated_info.st_mode) != 0o755
    ):
        raise ValueError("deploy/generated must be root-owned with mode 0755 in file-secret mode")
    if (
        not stat.S_ISDIR(secrets_info.st_mode)
        or secrets_info.st_uid != 0
        or secrets_info.st_gid != FILE_SECRET_GID
        or stat.S_IMODE(secrets_info.st_mode) != 0o711
    ):
        raise ValueError("deploy/generated/secrets must be root:GID 60000 with mode 0711")


def validate_private_tree(path):
    """Reject group/world-accessible files anywhere in a local backup tree."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode):
        raise ValueError(f"{path.name} must not be a symlink")
    if not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError(f"{path.name} and its contents must be private (directories 0700, files 0600)")

    def visit(entry):
        item = entry.lstat()
        if stat.S_ISLNK(item.st_mode):
            raise ValueError(f"{entry.name} in {path.name} must not be a symlink")
        if stat.S_ISDIR(item.st_mode):
            if stat.S_IMODE(item.st_mode) & 0o077:
                raise ValueError(f"directories in {path.name} must not be accessible to group or others")
            try:
                children = list(entry.iterdir())
            except PermissionError:
                # A private root-owned directory cannot be read by the deploy user.
                return
            for child in children:
                visit(child)
            return
        if not stat.S_ISREG(item.st_mode) or stat.S_IMODE(item.st_mode) & 0o077:
            raise ValueError(f"files in {path.name} must be regular and mode 0600 or stricter")

    for child in path.iterdir():
        visit(child)


def check(root, require_file_secrets=False):
    root = root.resolve()
    files = (".env.local", ".env", "deploy/ops/.env.local", "deploy/observability/.env.local")
    for name in files:
        path = root / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            if name == ".env.local":
                raise ValueError(".env.local is missing; create private credentials first")
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"{name} must be a regular file, not a symlink")
        if stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError(f"{name} is accessible to other users; run chmod 600 {name}")
        if not info.st_mode & stat.S_IRUSR:
            raise ValueError(f"{name} is not owner-readable")
        parent = path.parent
        while parent != root.parent:
            parent_info = parent.lstat()
            if not stat.S_ISDIR(parent_info.st_mode):
                raise ValueError(f"{parent} must be a directory, not a symlink")
            if stat.S_IMODE(parent_info.st_mode) & 0o022:
                raise ValueError(f"{parent} is writable by other users; run chmod go-w {parent}")
            parent = parent.parent

    validate_private_tree(root / "backups")

    generated = root / "deploy/generated"
    if generated.is_symlink():
        raise ValueError("deploy/generated must not be a symlink")
    if generated.exists() and not generated.is_dir():
        raise ValueError("deploy/generated must be a directory")
    if generated.is_dir():
        generated_info = generated.lstat()
        if stat.S_IMODE(generated_info.st_mode) & 0o022:
            raise ValueError("deploy/generated must not be writable by group or others")
        for backup in generated.glob(".env-backup-*"):
            backup_info = backup.lstat()
            if (
                not stat.S_ISDIR(backup_info.st_mode)
                or backup_info.st_uid != 0
                or backup_info.st_gid != 0
                or stat.S_IMODE(backup_info.st_mode) != 0o700
            ):
                raise ValueError("environment rollback directories must be root-owned mode 0700 directories")
            try:
                saved_files = list(backup.iterdir())
            except PermissionError:
                # A root-only rollback directory is not enumerable by the
                # deploy user; its root ownership and 0700 mode are checked above.
                saved_files = None
            if saved_files is not None:
                for saved_file in saved_files:
                    saved_info = saved_file.lstat()
                    if (
                        not stat.S_ISREG(saved_info.st_mode)
                        or saved_info.st_uid != 0
                        or saved_info.st_gid != 0
                        or stat.S_IMODE(saved_info.st_mode) != 0o600
                    ):
                        raise ValueError("environment rollback files must be root-owned mode 0600 regular files")
    compose_env = generated / "compose.env"
    try:
        info = compose_env.lstat()
    except FileNotFoundError:
        info = None
    file_secret_mode = (
        info is not None
        and stat.S_ISREG(info.st_mode)
        and FILE_SECRET_MARKER in compose_env.read_text(encoding="utf-8").splitlines()
    )
    if require_file_secrets and not file_secret_mode:
        raise ValueError("production deployment requires active root-owned file-secret mode")
    if info is not None:
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("deploy/generated/compose.env must be a private regular file with mode 0600")
        if file_secret_mode:
            try:
                group = grp.getgrnam(FILE_SECRET_GROUP)
            except KeyError:
                raise ValueError("milk-secrets host group is missing") from None
            if group.gr_gid != FILE_SECRET_GID or group.gr_mem or any(
                user.pw_gid == FILE_SECRET_GID for user in pwd.getpwall()
            ):
                raise ValueError("milk-secrets must be GID 60000 with no host users")
            secrets_dir = generated / "secrets"
            try:
                dir_info = secrets_dir.lstat()
            except FileNotFoundError:
                raise ValueError("deploy/generated/secrets is missing") from None
            validate_secret_directories(generated_info, dir_info)
            try:
                entries = {item.name for item in secrets_dir.iterdir()}
            except PermissionError:
                # The execute-only directory intentionally prevents host users
                # outside the secret group from enumerating the secret names.
                entries = None
            if entries is not None and entries != FILE_SECRET_NAMES:
                raise ValueError("file-secret directory contains unexpected entries")
            for name in FILE_SECRET_NAMES:
                secret_path = secrets_dir / name
                try:
                    info = secret_path.lstat()
                except FileNotFoundError:
                    raise ValueError("a required file secret is missing") from None
                if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != FILE_SECRET_GID:
                    raise ValueError(f"{secret_path.name} must be a regular root:GID 60000 file")
                if stat.S_IMODE(info.st_mode) != 0o440:
                    raise ValueError(f"{secret_path.name} must have mode 0440")
                if info.st_mode & 0o002:
                    raise ValueError(f"{secret_path.name} must not be writable by others")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument(
        "--require-file-secrets",
        action="store_true",
        help="require the root-owned file-secret overlay (for production deployments)",
    )
    args = parser.parse_args()
    try:
        check(args.root, require_file_secrets=args.require_file_secrets)
    except ValueError as error:
        parser.exit(1, f"Private configuration check failed: {error}\n")
    print("Private configuration permissions verified; values not printed.")


if __name__ == "__main__":
    main()
