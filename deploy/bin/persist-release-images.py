#!/usr/bin/env python3
"""Persist successful release selections while the caller holds the deploy lock."""
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / '.env.local'
APPLICATIONS = {
    'api': ('API_IMAGE', 'hxjensu/bsut-schedule-api'),
    'web': ('WEB_IMAGE', 'hxjensu/bsut-schedule-frontend'),
    'excel': ('EXCEL_IMAGE', 'hxjensu/bsut-schedule-excel-processor'),
}
INFRASTRUCTURE = {
    'SCHEDULER_IMAGE': 'hxjensu/table-scheduler',
    'REDIS_IMAGE': 'hxjensu/table-redis',
    'POSTGRES_IMAGE': 'hxjensu/table-postgres',
    'CLAMAV_IMAGE': 'hxjensu/table-clamav-signatures',
    'MINIO_INIT_IMAGE': 'hxjensu/table-minio-init',
    'EDGE_IMAGE': 'hxjensu/table-edge',
}


def selections(component, environ):
    if component in APPLICATIONS:
        names = dict([APPLICATIONS[component]])
    elif component == 'infrastructure':
        names = INFRASTRUCTURE
        if not any(key in environ for key in (*names, 'IMAGE_TAG')):
            return {}
        if not all(key in environ for key in (*names, 'IMAGE_TAG')):
            raise ValueError('Infrastructure image overrides must be supplied together')
    else:
        raise ValueError('Expected api, web, excel, or infrastructure')
    values = {}
    for key, repository in names.items():
        value = environ.get(key, '')
        if not re.fullmatch(re.escape(repository) + r':sha-[0-9a-f]{40}', value):
            raise ValueError(f'Invalid release image for {key}')
        values[key] = value
    if component == 'infrastructure':
        tag = environ['IMAGE_TAG']
        if not re.fullmatch(r'sha-[0-9a-f]{40}', tag) or any(
            value.rsplit(':', 1)[1] != tag for value in values.values()
        ):
            raise ValueError('Infrastructure image tags must match IMAGE_TAG')
        values['IMAGE_TAG'] = tag
    return values


def persist(path, values):
    if not values:
        return
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError('.env.local must be a private regular file')
    text = path.read_text(encoding='utf-8')
    lines = text.splitlines(keepends=True)
    seen = set()
    result = []
    pattern = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=')
    for line in lines:
        match = pattern.match(line)
        key = match.group(1) if match else None
        if key in values:
            if key in seen:
                raise ValueError(f'Duplicate {key} in .env.local')
            seen.add(key)
            result.append(f'{key}={values[key]}\n')
        else:
            result.append(line)
    if result and not result[-1].endswith('\n'):
        result[-1] += '\n'
    result.extend(f'{key}={value}\n' for key, value in values.items() if key not in seen)
    fd, temp_name = tempfile.mkstemp(prefix='.env.local.release.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as stream:
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode))
            temp_info = os.fstat(stream.fileno())
            if (temp_info.st_uid, temp_info.st_gid) != (info.st_uid, info.st_gid):
                os.fchown(stream.fileno(), info.st_uid, info.st_gid)
            stream.writelines(result)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
        directory = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def main():
    if len(sys.argv) != 2:
        raise ValueError('Usage: persist-release-images.py api|web|excel|infrastructure')
    persist(ENV_FILE, selections(sys.argv[1], os.environ))
    print('Successful release image selections recorded in .env.local; values not printed.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f'Failed to persist release image selection: {exc}')
