#!/bin/sh
# Server settings live in .env.local; retain .env as an optional legacy fallback.
set -eu
cd "$(dirname "$0")/../.."
# An optional workstation override keeps the verified Excel upload images even
# when .env.local or generated network settings are recreated.
compose_files="-f docker-compose.yml"
if [ -f .excel-upload.compose.yml ]; then
  compose_files="$compose_files -f .excel-upload.compose.yml"
fi
# Compose file secrets activate only after the migration tool writes the
# non-secret marker to deploy/generated/compose.env; keep this override last.
if [ -f deploy/generated/compose.env ] && grep -qx 'MILK_FILE_SECRETS=1' deploy/generated/compose.env; then
  compose_files="$compose_files -f docker-compose.file-secrets.yml"
fi
if [ -f .env ]; then
  exec docker compose --env-file .env --env-file .env.local \
    --env-file deploy/generated/compose.env $compose_files "$@"
fi
exec docker compose --env-file .env.local --env-file deploy/generated/compose.env $compose_files "$@"
