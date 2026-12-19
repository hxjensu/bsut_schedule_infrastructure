#!/bin/sh
# Resolve the same database identity for Hanami CLI and the application.
set -eu
cd "$(dirname "$0")/../.."
case "${1:-}" in
  create|migrate|seed|version) ;;
  *) echo 'Usage: db.sh create|migrate|seed|version' >&2; exit 2 ;;
esac
[ "$#" -eq 1 ] || exit 2
# A one-off Compose command overrides the service command, so it must load the
# file secret itself. In file-secret mode DATABASE_URL is intentionally empty
# and DATABASE_URL_FILE points to the mounted secret. The regular API startup
# handles this, but invoking Hanami directly bypasses that startup path.
if [ "$1" = migrate ]; then
  set -- migrate --no-dump
fi
exec deploy/bin/compose.sh run --rm --no-deps --entrypoint /bin/sh api_geteway \
  -c '
    if [ -n "${DATABASE_URL_FILE:-}" ]; then
      if [ ! -r "$DATABASE_URL_FILE" ]; then
        echo "DATABASE_URL_FILE is not readable in the API container" >&2
        exit 1
      fi
      DATABASE_URL=$(cat "$DATABASE_URL_FILE")
      if [ -z "$DATABASE_URL" ]; then
        echo "DATABASE_URL_FILE is empty" >&2
        exit 1
      fi
      export DATABASE_URL
    fi
    exec bundle exec hanami db "$@"
  ' sh "$@"
