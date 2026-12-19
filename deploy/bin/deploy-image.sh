#!/bin/sh
# Deploy one immutable, already-scanned application image from Docker Hub.
set -eu
cd "$(dirname "$0")/../.."
case "${MILK_REQUIRE_FILE_SECRETS:-1}" in
  1) python3 deploy/bin/check-private-config.py --require-file-secrets ;;
  0) python3 deploy/bin/check-private-config.py ;;
  *) echo 'MILK_REQUIRE_FILE_SECRETS must be 0 or 1' >&2; exit 2 ;;
esac

service=${1:-}
case "$service" in
  api) image=${API_IMAGE:-} ; expected=hxjensu/bsut-schedule-api ; services="api_geteway outbox_relay media_sanitizer notice_export_worker schedule_generation_worker" ;;
  web) image=${WEB_IMAGE:-} ; expected=hxjensu/bsut-schedule-frontend ; services="schedule_web" ;;
  excel) image=${EXCEL_IMAGE:-} ; expected=hxjensu/bsut-schedule-excel-processor ; services="excel_processor" ;;
  *) echo 'Usage: deploy-image.sh api|web|excel' >&2; exit 2 ;;
esac

tag=${image##*:}
if [ "${image%:*}" != "$expected" ] || [ "${tag#sha-}" = "$tag" ] \
  || [ "${#tag}" -ne 44 ]; then
  echo 'Expected a Docker Hub image tagged sha-<40-character-commit>' >&2
  exit 2
fi
digest=${tag#sha-}
case "$digest" in *[!0-9a-f]*) echo 'Invalid immutable image tag' >&2; exit 2 ;; esac

# A host-side lock serializes deploys initiated by separate GitHub repositories.
lock_file=deploy/.deploy.lock
if [ ! -e "$lock_file" ]; then
  (umask 022; : > "$lock_file")
fi
exec 9< "$lock_file"
flock -x 9

deploy/bin/compose.sh config --quiet
deploy/bin/compose.sh pull $services
if [ "$service" = api ]; then
  # Snapshot PostgreSQL before running migrations. The archive is private and
  # verified before it is eligible for retention cleanup.
  # deploy/generated is root-owned and non-writable in file-secret mode.
  backup_dir=${DEPLOY_BACKUP_DIR:-backups/automatic}
  umask 077
  mkdir -p "$backup_dir"
  chmod 700 "$backup_dir"
  backup_file=$(mktemp "$backup_dir/postgres-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX.dump")
  chmod 600 "$backup_file"
  if ! deploy/bin/compose.sh exec -T db sh -c \
    'pg_dump --format=custom --no-owner --no-privileges --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"' \
    > "$backup_file"; then
    rm -f -- "$backup_file"
    echo 'PostgreSQL backup failed; API migrations were not started.' >&2
    exit 1
  fi
  # pg_restore requires a seekable custom archive. docker compose exec streams
  # stdin, which pg_restore cannot seek, so stage the private dump in the DB
  # container's ephemeral /tmp and remove it on every exit path.
  check_file="/tmp/postgres-backup-check-${digest}-$$.dump"
  cleanup_check_file() {
    deploy/bin/compose.sh exec -T db rm -f -- "$check_file" >/dev/null 2>&1 || true
  }
  trap cleanup_check_file EXIT
  if ! deploy/bin/compose.sh exec -T db sh -c 'cat > "$1"' sh "$check_file" < "$backup_file"; then
    cleanup_check_file
    trap - EXIT
    rm -f -- "$backup_file"
    echo 'PostgreSQL backup staging failed; API migrations were not started.' >&2
    exit 1
  fi
  if ! deploy/bin/compose.sh exec -T db pg_restore --list "$check_file" >/dev/null; then
    cleanup_check_file
    trap - EXIT
    rm -f -- "$backup_file"
    echo 'PostgreSQL backup verification failed; API migrations were not started.' >&2
    exit 1
  fi
  cleanup_check_file
  trap - EXIT
  python3 - "$backup_dir" <<'PY'
import pathlib
import sys

backups = sorted(pathlib.Path(sys.argv[1]).glob("postgres-*.dump"),
                 key=lambda path: path.stat().st_mtime, reverse=True)
for old in backups[7:]:
    old.unlink()
PY
  # Run the new API's backward-compatible migrations before replacing processes.
  deploy/bin/db.sh migrate
fi
deploy/bin/compose.sh up -d --no-deps --wait --wait-timeout 240 $services

if [ "$service" = api ]; then
  # The optional console shares the API image; refresh it only when active.
  ops_console_ids=$(deploy/bin/compose.sh --profile operations ps -q ops_console)
  if [ -n "$ops_console_ids" ]; then
    deploy/bin/compose.sh --profile operations up -d --no-build --no-deps --wait --wait-timeout 120 ops_console
  fi
fi

case "$service" in
  api) deploy/bin/compose.sh exec -T api_geteway curl -fsS --max-time 5 http://127.0.0.1:2300/readyz >/dev/null ;;
  web) deploy/bin/compose.sh exec -T --index 1 schedule_web curl -fsS --max-time 5 http://127.0.0.1:3000/readyz >/dev/null ;;
  excel) deploy/bin/compose.sh exec -T excel_processor python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=5)" ;;
esac
python3 deploy/bin/compose-security-summary.py --check-runtime --ignore-runtime-service clamav_signatures
python3 deploy/bin/persist-release-images.py "$service"
echo "Deployment completed: $service $image"
