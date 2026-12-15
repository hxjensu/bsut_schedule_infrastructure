# Secret storage and rotation runbook — 2026-12-15

## Current controls and remaining exposure

The infrastructure repository creates `.env.local`, `deploy/ops/.env.local`, and `deploy/observability/.env.local` with restrictive file permissions. `deploy/bin/check-private-config.py` verifies that private configuration is regular, owner-readable, mode `0600`, and not inside a group/world-writable directory. The files are ignored by Git, Docker build contexts exclude environment files and private keys, CI uses GitHub Actions secrets, and Gitleaks scans tracked source.

These controls protect files from other unprivileged host accounts. They do **not** hide values from users who can control the Docker daemon. Compose expands secrets into container environment metadata; Docker administrators can retrieve them through `docker inspect`, and processes in the container may read their own environment. Membership in the `docker` group is effectively root access. The current stack does not use file-mounted Compose secrets or a runtime secret manager.

Use `python3 deploy/bin/compose-security-summary.py` to inspect effective service settings and running container identities. It prints sensitive environment variable **names only** and suppresses resolved values and command errors. For checks that do not need rendered configuration, prefer `./deploy/bin/compose.sh config --quiet`, `./deploy/bin/compose.sh config --services`, or `./deploy/bin/compose.sh config --images`. Never paste full `docker compose config`, `docker inspect`, `/proc/*/environ`, or `env` output into logs, tickets, chat, or reports.

## Credential exposure in this audit session

A diagnostic command accidentally printed resolved Compose environment values into this session. No values were copied into Git, the audit report, or generated evidence files. Treat the local credentials resolved by that command as disclosed and rotate them at the next controlled maintenance window. The stack is currently active, so this audit did not edit `.env.local`, alter database or object-store users, or restart services; changing only the file would make running and newly recreated services disagree and can lock out the application.

Rotate the affected credentials as one coordinated operation:

1. Prepare and verify current PostgreSQL and MinIO backups; keep the recovery materials encrypted and separate from the application checkout.
2. Generate new unique credentials directly into a private file, with `umask 077`; do not print them in command output. Do not reuse a password across PostgreSQL, Redis, MinIO, JWT signing, Rails sessions, or administrator accounts.
3. Update the actual PostgreSQL role, Redis authentication, and MinIO users as well as the corresponding private configuration. A change to `.env.local` alone does not rotate credentials stored in persistent data or active services.
4. Switch API, Rails, Excel, scheduler, ops, and storage consumers in a maintenance window. Changing the JWT signing key invalidates existing tokens; changing `SECRET_KEY_BASE` invalidates Rails sessions. Verify login, readiness, uploads, downloads, background jobs, and admin operations before closing the window.
5. Re-run the permission and secret scans. Remove superseded credentials from encrypted backups only according to the retention policy; never store the decryption key beside the backup.

If any of these credentials were reused outside this workstation, rotate those copies too. This runbook deliberately contains no credential values.

## Minimum host and GitHub protections

- Keep private files mode `0600`; keep their parent directories inaccessible to other users. Run `python3 deploy/bin/check-private-config.py` before deployment.
- Restrict shell and Docker-socket access to named operators. Do not expose the Docker API over TCP without mutually authenticated TLS and an explicit access policy.
- Keep deployment credentials in a protected GitHub `production` Environment. Use a dedicated, narrowly scoped deploy key and Docker Hub token; rotate/revoke them when an operator leaves. Do not enable shell tracing around secret-bearing steps.
- Do not pass secrets as build arguments, Dockerfile `ARG`/`ENV`, image labels, command-line arguments, or release metadata. Keep `.env.local`, keys, and generated secrets out of image contexts.
- Encrypt off-host copies of environment and recovery data (for example with SOPS and an age recipient); store the age private key separately, offline or in a managed secret store. Encryption of a backup does not replace mode `0600` on the active configuration.
- Treat raw Compose rendering and Docker inspection as secret-bearing operations. Store only sanitized summaries in audit artifacts.

## Longer-term runtime design

Move production credentials to a managed secret store or file-mounted Compose secrets. Before switching, add and verify file-based secret loading for each consumer (API, Rails, Excel processor, PostgreSQL, Redis, and MinIO), ensure the mounted file is readable only by the service identity, and test fresh startup plus restart against a restored copy of real data. The repository's present applications primarily consume environment variables, so changing only the Compose YAML to `secrets:` would not make them read the mounted files and is not a safe standalone change.

## 2026-12-15 runtime recheck

`python3 deploy/bin/check-private-config.py` again returned a pass without printing values. The sanitized Compose summary confirms that sensitive keys are still injected into API, Rails, Excel, database, Redis, MinIO, initializer, and operations service environments. No `secrets:` mount or per-consumer `_FILE` integration exists in the active Compose path. Container administrators can still read the values through Docker metadata, so the file permission check is necessary but does not complete secret-storage hardening. No credential was changed and no service was restarted during this recheck.

## File-reading compatibility layer — source-only phase

The API, Rails web, Excel processor, and MinIO initializer now accept explicit `*_FILE` paths for their supported credentials. A present file path takes precedence over the matching legacy environment variable. The readers reject relative paths, symlinks/non-regular files, files writable by group or others, oversized files, empty values, invalid UTF-8, and NUL bytes. Errors identify only the variable name and error class; they do not include file contents.

This is only application-side compatibility. The active `docker-compose.yml` still passes raw secret values as environment variables and does not mount Docker secrets. Nothing changes until the compose wiring, secret file provisioning and a reviewed rollout are completed. The file readers load values into the service process environment because existing frameworks and libraries read `ENV`; Docker daemon administrators and host root remain privileged and can inspect a running process. Do not claim runtime secrets are hidden until the Compose migration is applied and verified.

## Opt-in Compose file-secrets migration — added, not activated

`docker-compose.file-secrets.yml` now defines a file-backed overlay for API/workers, Rails, Excel, PostgreSQL, Redis, MinIO, initializer, and ops-console credentials. `deploy/bin/migrate-env-secrets.py` is intended to capture the effective current Compose values, write root-owned `0440` files readable by a dedicated host group with GID `60000`, preserve private rollback copies, remove corresponding assignments from local env files, and enable the overlay marker. `deploy/bin/check-private-config.py` validates the manifest and permissions. The API, Rails, Excel, and MinIO source readers support the documented `*_FILE` inputs; PostgreSQL and MinIO image entrypoints support file variables, while Redis is configured from a generated protected config file.

Secret files are staged under a root-only `0700` directory and the completed 13-file manifest is atomically renamed into place. A write/chown failure deletes its private staging directory. The later env rewrite and Compose validation use a private rollback copy; the migration refuses an existing secret directory rather than merging or overwriting credentials.

**The migration script has not been run.** The current local/production stack remains in environment-variable mode, and the Docker daemon can still inspect its environment. The overlay resolution and syntax were checked, but no migration, container recreation, image build, application test, or restore drill was performed. Do not run the migration against the active host until the generated secret group/files, rollback copies, backup/restore rehearsal, and a maintenance window have been reviewed. After it is run, containers must be recreated for the new mounts to take effect; restarting alone is not enough to replace existing container configuration. Preserve the old files and credentials until login, API, database, Redis, upload, and object-storage checks pass.

## Migration implementation hardening — 2026-12-15

The migration now requires the dedicated host group `milk-secrets` (GID 60000) to have no host users, rejects control characters and secrets larger than 64 KiB, and publishes the secret directory with mode `0711`: root has full access, the container group can traverse known file names, and other host users can traverse known paths but cannot list or read directory contents. Secret files remain root-owned, group-readable, mode `0440`.

Atomic environment-file rewrites preserve original UID/GID and rollback restores those identities. If `deploy/generated/compose.env` did not exist before a failed migration, rollback removes the new file rather than leaving stale `/run/secrets/...` placeholders. Bandit High/Medium and Semgrep security scans of the migration script reported zero findings after these changes. This migration remains source-only and has not been executed; current container environment values are unchanged.

## Current host state recheck — 2026-12-15

- `.env`, `.env.local`, and `deploy/generated/compose.env` are mode `0600`; `deploy/generated` is mode `0700`. These file permissions pass `deploy/bin/check-private-config.py` but do not prevent Docker administrators from reading the values already in running container `Config.Env`.
- The file-secret marker is absent and the `milk-secrets` host group with GID `60000` does not exist. `sudo -n groupadd --system --gid 60000 milk-secrets` was rejected because this session has no non-interactive sudo authentication. No host group, secret file, rollback copy, or environment file was modified.
- A direct inspect of active containers confirmed that API, Rails, Excel, PostgreSQL, Redis, MinIO, and worker containers still have sensitive environment entries. The overlay is opt-in and has not been applied. Complete group creation and migration from a privileged maintenance session following the runbook; existing containers remain exposed through Docker inspection until they are recreated.
- `compose-security-summary.py` now reports actual runtime read-only-root, capability-drop, and no-new-privileges flags alongside Compose declarations. This catches stale containers that have not been recreated after hardening changes.

## Per-container secret exposure — 2026-12-15

Runtime inspection found that unrelated active containers, including PostgreSQL, Redis, and MinIO, each retain the broad set of sensitive values in `Config.Env` (database/Redis URLs and passwords, JWT and Rails keys, MinIO credentials, and admin seed credentials). Values were not printed. The current Compose configuration resolves to service-specific secret keys for those infrastructure containers, which confirms stale runtime container definitions rather than a need to copy more secrets into them. Docker administrators can inspect all of these values, and processes inside a container can read their own environment.

The existing file-secret migration and overlay are still opt-in and were not run because host group creation requires privileged authentication. The updated runtime summary reports unexpected sensitive environment key names without exposing values. Remediation requires a reviewed Compose recreation after backup/restore preparation, then verifying that each container has only the secrets its service needs. Do not treat a restart as sufficient; it must recreate container configuration.

Infrastructure and app-image deployment now run the strict runtime comparison after updating services and fail the release if unexpected sensitive environment keys remain. This turns the current observed leak into a deployment gate; it does not remove credentials from already-running containers. Use the file-secret migration to move values out of Compose environment variables after creating the dedicated group and rehearsing recovery.

## Local secret-storage follow-up — 2026-12-15

Checked file metadata without printing values: `.env`, `.env.local`, `deploy/ops/.env.local`, and `deploy/observability/.env.local` are all regular mode `0600` files; `deploy/generated` is mode `0700`. Git ignore rules exclude env files and generated configuration. The dedicated `milk-secrets` host group is absent, `deploy/generated/secrets` has not been created, and non-interactive sudo is unavailable in this session, so the migration was not executed. Running containers still have environment-based secret values in Docker metadata until a later controlled migration and recreation.

The private-config checker now rejects group/other-writable `deploy/generated` because that directory contains the protected secret child directory. Three checker tests pass. Gitleaks 8.30.1 found four historical and six current tracked-tree `generic-api-key` matches. Manual review found references to API image/revision identifiers and public crypto test-vector material, not a confirmed live credential. The values were redacted and not printed. Continue rotating any credential that was shared outside the private repository or appeared in a deployment log; these local findings alone did not establish that production credentials were exposed.

## Secret directory parent ownership follow-up — 2026-12-15

Source review found that the migration left `deploy/generated` owned by the checkout user. Even with a root-owned secret child, that owner could rename or replace the child directory. The migration now transfers the parent to `root:root` mode `0755`; the secret child uses `root:milk-secrets` mode `0711`, and each required file remains `root:milk-secrets` mode `0440`. This lets Compose resolve known secret file paths without granting host users directory listing or file reads, while preventing the checkout owner from replacing the directory. The private-config checker now verifies these owners/modes and checks the required manifest without requiring host users to enumerate the execute-only directory. Focused tests validate the directory policy. The live migration has not run; this is source-level remediation only.


Backup names now derive from each repository-relative path, and a regression test verifies all configured env-file paths map uniquely. The existing migration input list did not contain a collision; path-qualified names are defensive against future additions. The checker also tolerates non-root deployment users being unable to enumerate the root-only `0700` rollback directories while still validating each directory's root ownership and mode. The migration now runs the private-config checker on the newly written file-secret layout before accepting the Compose configuration. The migration remains unapplied locally because the required host group and privileged access are unavailable.

## Local checkout permissions and secret scan — 2026-12-15

A permission audit found API `.env.local` and `.env.test`, plus Rails `config/master.key`, at mode `0666`; the app checkout had 821 group/other-writable directories and 3,540 files. I removed group/other write bits across the app checkouts and tracked infrastructure files, set those credential files to `0600`, and made public env examples `0644`. Verification found zero group/other-writable regular files or directories under `apps/` and zero writable tracked files in the infrastructure repository. File contents and service processes were not changed.

Gitleaks 8.30.1 found no current/history secrets in the API (149 commits), Rails web (699 commits), or frontend (65 commits). It reported one generic-key false positive in the Excel release note because a public image name/tag was mistaken for a credential. The tracked API `.env.test` produced no Gitleaks finding; still replace it with a sample file before repository transfer unless its test-only values are required. The file-secret Compose overlay is still disabled, the `milk-secrets` group is absent, and runtime container environments still expose credentials to Docker administrators. Local file-mode hardening does not change that runtime exposure.


## File-secret overlay fail-closed validation — 2026-12-15

The migration now validates the resolved `operations` Compose model before accepting the change. It requires the exact 13-secret manifest, correct root secret source paths, narrowly scoped per-service mounts, matching `*_FILE` environment mappings, and valid Redis command/healthcheck references. It rejects any secret mounts or file mappings on unrelated services. This closes a source-level gap where environment assignments could have been removed without proving that every service still had a usable secret file. The actual local Compose model passed the check; eight focused tests and Semgrep's 79-rule targeted audit passed.

The migration is still not active on this host. The `milk-secrets` group (GID 60000) does not exist, there is no `deploy/generated/secrets` directory or active marker, and privileged authentication is unavailable in this session. Running containers still retain environment-based secrets in Docker metadata. No secret values or files were changed.


## External management-container runtime check — 2026-12-15

The deploy-time runtime summary now includes unmanaged containers attached to the local Docker engine. It detects Docker socket read-write mounts, public binding of common database/control ports, and unsafe Portainer runtime settings without reading container environment values. Tests cover externally published Redis and Portainer cases and confirm loopback-bound ports are not classified as public. The live check identifies the current Portainer extension as a risk; it was not altered. Secret file migration remains inactive pending root-owned secret setup.


## Final private-config validation — 2026-12-15

Extended `check-private-config.py` to inspect the local `backups/` tree recursively and reject symlinks, non-regular entries, or group/other-accessible files and directories. This prevents backup copies of environment credentials from silently inheriting permissive permissions. The new regression test passes; all five private-config tests pass. Local backup permissions were tightened earlier in the audit, and the checker passes on the current checkout. This does not create off-host backups or replace a restore rehearsal.

## Latest secret-storage verification — 2026-12-16

The local files remain ignored by Git and mode `0600`; `deploy/generated` is mode `0700`. `check-private-config.py` passes without printing values, and all 11 deployment security tests pass. The host still has no `milk-secrets` group, no `deploy/generated/secrets` file-secret tree, and no `MILK_FILE_SECRETS=1` marker. Running containers still expose secret values in Docker `Config.Env`; file-secret migration has not been applied. This session's unprivileged account cannot run noninteractive sudo, so the root-owned `0440` secret files and Compose overlay cannot be created here. Do not bypass this by using Docker as a substitute for the host root workflow.

When host administrator access is available, follow [the deployment guide migration steps](../../deploy/DEPLOYMENT_GUIDE.md#file-backed-compose-secrets). The migration must be followed by the documented backup and maintenance-window rollout, recreation of services, and verification that `docker inspect` shows only `_FILE` paths (never print the environment values). Rotate credentials that may have appeared in the earlier diagnostic output; changing `.env.local` without rotating the actual PostgreSQL, Redis, and MinIO credentials is not sufficient.

## Follow-up disclosure and local recovery — 2026-12-15

A second diagnostic rendered resolved Compose environment values into tool output while checking the local Compose model. The values were not copied to Git, this runbook, or scan artifacts. Treat every local credential rendered by that command as disclosed. The coordinated rotation above remains required before this checkout is used on a shared or production host; do not merely edit `.env.local`, because database, Redis, and MinIO credentials also have active/persistent state.

The local stack was recreated after correcting runtime settings and is healthy. The restart did not remove named volumes. Sensitive values remain visible to Docker administrators through runtime `Config.Env` because the file-secret migration has not been activated; file permissions alone do not solve that exposure. The local `.env.local` and generated file modes were verified without printing contents.

## Production deployment secret-mode guard — 2026-12-16

The infrastructure `deploy.sh` and application `deploy-image.sh` now accept `MILK_REQUIRE_FILE_SECRETS=1`; in that mode the existing private-config checker requires the marker and validates the complete root-owned secret tree before image pulls or service changes. All four repository deployment workflows set this value in the remote command, and both scripts now require it by default. Direct Compose-based local development remains unchanged. Focused tests confirmed the deployment scripts refuse to proceed when the marker/tree is absent, before any Compose mutation. This protects future CI deployment, but does not migrate or rotate the current host's credentials. The current checkout remains in legacy env mode until an administrator completes the migration above.

The guard is now fail-closed by default in both deploy scripts; setting `MILK_REQUIRE_FILE_SECRETS=0` is an explicit local-only opt-out. It must not be used on a shared/production host. The changes are committed locally across infrastructure/API/Rails/Excel as `895ade0`, `ecb4a40`, `570d567`, and `b9cbe84`; they are not pushed to the unavailable personal account.
