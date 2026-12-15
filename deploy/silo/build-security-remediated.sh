#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source_commit="44e848fedf8cec3d8c0da4b1aa8422390a2b7a8b"
image_tag="${1:-milk-security-audit-silo:ws-1.5.0-security-20261207}"
work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT

git clone --quiet --filter=blob:none https://github.com/pgsty/silo.git "$work_dir/source"
git -C "$work_dir/source" checkout --quiet "$source_commit"
git -C "$work_dir/source" apply "$repo_root/deploy/silo/gobwas-ws-1.5.0.patch"

docker run --rm --platform linux/amd64 \
  -v "$work_dir/source:/src" -w /src \
  golang:1.27.4-bookworm@sha256:ce59b41415e2524ae99926fe1f37ce48ba8c194dcbd2a56a65436cdcefa2bd34 sh -ec '
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends git
    git config --global --add safe.directory /src
    ldflags="$(go run buildscripts/gen-ldflags.go)"
    CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build \
      -buildvcs=false -tags kqueue -trimpath --ldflags "$ldflags" -o /src/silo .
  '

mkdir -p "$work_dir/context"
cp "$work_dir/source/silo" "$work_dir/source/Dockerfile.distroless" \
  "$work_dir/source/LICENSE" "$work_dir/source/NOTICE" \
  "$work_dir/source/CREDITS" "$work_dir/context/"
docker build --sbom=true --no-cache --platform linux/amd64 \
  -t "$image_tag" -f "$work_dir/context/Dockerfile.distroless" "$work_dir/context"
printf 'Built %s from pgsty/silo commit %s with gobwas/ws v1.5.0\n' \
  "$image_tag" "$source_commit"
