#!/bin/sh
# Scan staged Git changes without sending source or findings over the network.
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd -P)
image='zricethezav/gitleaks@sha256:cdbb7c955abce02001a9f6c9f602fb195b7fadc1e812065883f695d1eeaba854'
if [ "$#" -eq 0 ]; then
  set -- "$root" "$root/apps/api_geteway" "$root/apps/schedule_web" \
    "$root/apps/excel_processor" "$root/apps/frontend"
fi
for repo do
  path=$(CDPATH= cd -- "$repo" && pwd -P)
  git -C "$path" rev-parse --git-dir >/dev/null
  printf 'Scanning staged changes in %s\n' "$path"
  docker run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,noexec,size=32m \
    --cap-drop ALL --security-opt no-new-privileges:true \
    --user "$(id -u):$(id -g)" \
    -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=/src \
    -v "$path:/src:ro" "$image" git /src --staged --redact=100 --no-banner
done
