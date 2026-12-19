#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
case "${MILK_REQUIRE_FILE_SECRETS:-1}" in
  1) python3 deploy/bin/check-private-config.py --require-file-secrets ;;
  0) python3 deploy/bin/check-private-config.py ;;
  *) echo 'MILK_REQUIRE_FILE_SECRETS must be 0 or 1' >&2; exit 2 ;;
esac
if [ -f deploy/generated/compose.env ] && grep -qx 'MILK_FILE_SECRETS=1' deploy/generated/compose.env; then
  # The generated directory is root-owned in file-secret mode. Regenerating it
  # would change its permissions and erase the file-secret marker and paths.
  [ -f deploy/generated/lan.geo ] && [ -f deploy/generated/network.json ] || {
    echo 'Generated network configuration is missing; restore it before deploying.' >&2
    exit 1
  }
  echo 'Using existing generated network configuration in file-secret mode.'
else
  python3 deploy/bin/prepare-discovery.py
fi
lock_file=deploy/.deploy.lock
if [ ! -e "$lock_file" ]; then
  (umask 022; : > "$lock_file")
fi
exec 9< "$lock_file"
flock -x 9
deploy/bin/compose.sh config --quiet
deploy/bin/compose.sh pull
python3 deploy/bin/retire-discovery.py
# Bring persistent dependencies up before migrations; no service registry required.
deploy/bin/compose.sh up -d --no-build --wait --wait-timeout 120 db redis minio scheduler
deploy/bin/compose.sh up -d --no-build minio_init
deploy/bin/db.sh migrate
# New Rails workload catalog requires the matching API before web recreation.
deploy/bin/compose.sh up -d --no-build --no-deps --wait --wait-timeout 180 api_geteway
# Start the remaining services without coupling rollout success to the optional
# signature updater's container health. Critical services are checked explicitly
# below and by the runtime security gate.
deploy/bin/compose.sh up -d --no-build
# Keep an explicitly enabled ops console on the same reviewed Compose revision.
ops_console_ids=$(deploy/bin/compose.sh --profile operations ps -q ops_console)
if [ -n "$ops_console_ids" ]; then
  deploy/bin/compose.sh --profile operations up -d --no-build --no-deps --wait --wait-timeout 120 ops_console
fi
# Host-level firewall and systemd timers are installed once during bootstrap
# with sudo. CI deployments run as the restricted Docker deployment account and
# never execute changing checkout code as root.
if [ "$(id -u)" -eq 0 ]; then
  python3 deploy/bin/install-project-firewall.py
  python3 deploy/bin/install-recovery.py
  python3 deploy/bin/install-signature-refresh.py
fi
# Signature freshness is reported separately: CDN outages must not block page availability.
for service in api_geteway schedule_web; do
  case "$service" in api_geteway) port=2300 ;; schedule_web) port=3000 ;; esac
  container_ids=$(deploy/bin/compose.sh ps -q "$service")
  if [ -z "$container_ids" ]; then
    echo "$service has no running containers." >&2
    exit 1
  fi
  for container_id in $container_ids; do
    attempt=0
    until docker exec "$container_id" curl -fsS --max-time 3 \
        "http://127.0.0.1:$port/readyz" >/dev/null 2>&1; do
      attempt=$((attempt + 1))
      if [ "$attempt" -ge 45 ]; then
        echo "$service container $container_id readiness failed; inspect service logs." >&2
        exit 1
      fi
      sleep 2
    done
  done
done
deploy/bin/compose.sh exec -T nginx nginx -t
echo 'ClamAV signature updater is excluded from release health gates by operator policy.'
python3 deploy/bin/compose-security-summary.py --check-runtime --ignore-runtime-service clamav_signatures
python3 deploy/bin/persist-release-images.py infrastructure
deploy/bin/compose.sh ps
