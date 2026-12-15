# Container and deployment security audit — 2026-12-15

## Scope and safety

Read-only inspection of active containers, Compose configuration and local candidate images. Candidate images were rebuilt and scanned without replacing active containers. No service restart, deployment, firewall change, Portainer change or data mutation was performed. Evidence SARIF is under `evidence/2026-12-15-container-audit/`.

## Results

| Service/image | Scan result | Assessment/action |
| --- | --- | --- |
| API active image | Trivy: 153 package records, 60 unique High/Critical CVEs | Fails release gate. Findings include the bundled Debian ClamAV 1.4.6 packages (CVE-2026-76411, CVE-2026-76415, CVE-2026-76416, CVE-2026-76516), ImageMagick and OS packages. Refreshed candidate: 150 records, 58 unique CVEs; two unique CVEs disappeared, broad remediation remains. Several records have no fixed version in the scanner database. Review the complete SARIF before selecting package upgrades/removal.
| Excel, scheduler, web, ClamAV active images | Docker Scout found High CVEs CVE-2026-136270, CVE-2026-148636 and CVE-2026-84243 (some results are duplicated by package) | Rebuilt Excel, scheduler and ClamAV candidates each report CVE-2026-148636 only. Refreshed web Scout indexing failed because its Java DB artifact download returned an OCI `PROTOCOL_ERROR`; no clean result can be claimed.
| PostgreSQL, Redis, MinIO and edge | Docker Scout: no High/Critical findings in recorded candidate scans | No image finding from these scans. This is not a substitute for configuration/runtime review.
| MinIO initializer | Trixie candidate: one High, CVE-2026-148636, Debian Perl package, no fixed version reported | App uses Python plus a static `mc` binary; Perl is not used by its entrypoint. Consider a tested minimal runtime image that omits Perl, then rebuild and rescan before publishing. Not changed here.
| Portainer 2.45.4, active | 14 SARIF result entries / 13 unique CVEs | The service has read/write Docker socket access and management ports bound to all host interfaces. Docker socket access is root-equivalent. Do not expose the management ports to the public network; restrict by VPN/host firewall and upgrade after reviewing the remaining CVEs.
| Portainer 2.45.5 candidate | 10 entries / 9 unique CVEs | Newer candidate removes four entries, including two unique CVEs, but still has High/Critical results. It was pulled/scanned only; active Portainer was not changed.

### Runtime and configuration

- The active API-backed processes and Rails/Nginx containers inspected during this pass ran with UID 0 and writable root filesystems. Current checked-in Compose already sets non-root identities and read-only filesystems for the API workers and Rails; those settings are not present in the existing containers until they are recreated. This audit deliberately did not recreate them. Confirm a controlled rollout and verify `docker inspect` afterward.
- Scheduler Compose lacked an explicit `user:` even though its image declares UID 10001. Added `user: 10001:10001` as defense in depth; `deploy/bin/compose.sh config --quiet` passes. No running service was changed.
- Nginx still runs a root master to bind container port 80; changing to a rootless listener requires coordinated port, health-check and firewall-helper changes. No partial port change was made.
- ClamAV updater runs as root because its startup script seeds/signature files and recursively changes their ownership. Removing root requires redesigning named-volume initialization and verifying FreshClam permissions; not safe as a one-line Dockerfile change.
- Seven Trivy Dockerfile DS-0002 results identify absent explicit non-root `USER` lines. Several are legacy patch/build Dockerfiles not referenced by the active production Compose or release package; the main edge and signature updater need privileged startup behavior. Treat these as paths for cleanup/design, not as seven proven exploitable production services.
- Secret files are mode 0600 and are not tracked, and private-config checks passed earlier. Secrets passed as Compose environment remain visible to Docker administrators and the host root account.

## Changes in this pass

1. Set the scheduler service's Compose runtime UID to 10001, matching the image's declared non-root user.
2. Captured active and refreshed image scan SARIF. Large evidence files are gzip-compressed.
3. Recorded unresolved runtime and scanner findings without changing live services.

## Verification gaps / release decision

- Docker Scout could not finish the refreshed web image scan because the scanner failed to download its Java DB. The API has 58 unique High/Critical CVEs in the refreshed image scan. Excel, scheduler and ClamAV candidates retain CVE-2026-148636. The image gate must remain failing; do not publish/deploy these candidates as cleared.
- A Trivy executable was not available on PATH for an independent retry of the refreshed web scan.
- GitHub Actions status remains unavailable to this environment because private repository API calls were unauthenticated and `gh` is not installed. Review each repository's Actions page.
- No production host was scanned, no backups were restored, and no deployment was performed.

## Refreshed Trivy image gates — 2026-12-15

Trivy 0.77.0 refreshed its vulnerability database and rescanned current local candidates. Evidence is in `evidence/2026-12-15-final-followup/trivy-latest-*.json.gz`:

| Candidate | Records | Unique CVEs | Critical |
| --- | ---: | ---: | --- |
| API `proxy-build-20261215` | 150 | 56 | 1 unique (`CVE-2026-6653`) |
| Rails `rails-refresh-20261215` | 50 | 13 | 0 |
| Excel `gunicorn-fix-20261215` | 47 | 11 | 0 |
| Scheduler `trixie-security-followup-20261215` | 47 | 11 | 0 |
| ClamAV `refresh-20261215` | 56 | 20 | 1 unique (`CVE-2026-6653`) |
| MinIO initializer `trixie-security-followup-20261215` | 47 | 11 | 0 |
| Redis `security-audit-20261215` | 0 | 0 | 0 |
| Edge `rebuilt-20261215` | 0 | 0 | 0 |
| PostgreSQL `security-audit-20261215` | 274 | 139 | 13 unique; local candidate not rebuilt in this follow-up |

The digest-scoped VEX removed only Perl `CVE-2026-148636` from Excel and Scheduler after the checker confirmed `CPAN::Meta::YAML` is absent. It does not clear either image: each still has 47 High records across 11 CVEs. The API and ClamAV image Critical is `CVE-2026-6653` in `libxml2`; Trivy reports no fix version in these records. PostgreSQL must be rebuilt and rescanned before its result can be used for a release decision. Redis and edge passed only this local image scan; runtime and configuration findings remain separate.

Added Trivy 0.77.0 High/Critical image gates before Docker Scout and image publication in the root infrastructure, API, Rails, and Excel workflows. The gate consumes the exact-image VEX for Perl where the helper generated one, uploads SARIF when configured, and keeps reports as workflow artifacts. No GitHub account was accessed, no hosted run was requested, and no image was published or deployed. Since the scanned candidates contain High/Critical findings, these gates should fail and prevent publication until the images are remediated or findings receive narrowly justified, scanner-supported dispositions.

## References

- [Portainer upstream releases](https://github.com/portainer/portainer/releases?after=edge_m2)
- [Clamby gem scanner configuration](https://www.rubydoc.info/gems/clamby/1.6.11)

## Follow-up: initializer runtime and deploy secret preflight

An isolated initializer candidate built from pinned `python:3.11-alpine3.23` (digest `sha256:3e6740f02c2a48bfcf675c39ae0f456153667d9d87c1e5bb2e13ff848dba307f`) eliminated the Debian Perl finding but Docker Scout found four High SQLite findings: CVE-2026-119373, CVE-2026-119374, CVE-2026-119379 and CVE-2026-119586; no fixed versions were reported. The candidate ran Python TLS initialization and `mc --version` as UID 65532 under a read-only filesystem with dropped capabilities. The current Trixie Dockerfile is retained; no full object-storage integration test was run for the candidate. Evidence: `evidence/2026-12-15-container-audit/minio-init-alpine-scout.sarif.json.gz`.

The per-image deployment entrypoint previously skipped the private configuration check used by the full deployment script. It now runs `check-private-config.py` before reading Compose settings or pulling images. The check rejects world/group-readable secret files, symlinks and writable parent directories. Private configuration unit tests (2) and shell syntax validation passed, as did the check on the current local configuration. Secrets in container environment variables are still visible to Docker administrators and host root; this change does not provide a secret manager.


## 2026-12-15 local runtime and Portainer Scout follow-up

Docker Scout `v1.30.0` quickview and SARIF checks were completed for the active Portainer image and the already-pulled 2.45.5 candidate:

| Image | Scout quickview | SARIF result | Local image ID |
| --- | --- | --- | --- |
| `portainer/portainer-ce:2.45.4` (active) | 0 Critical, 14 High, 18 Medium; 10 High findings fixable | 14 High result entries / 13 unique CVEs across 10 packages | `sha256:18616fff2998f8ca0e8ebe7f028658ae1682859cf43f212f81a849c1093ad639` |
| `portainer/portainer-ce:2.45.5` (candidate) | 0 Critical, 10 High, 6 Medium; 6 High findings fixable | 10 High entries / 9 unique CVEs across 7 packages | `sha256:5511b5ce4f5d40edc4cacb639e1e901cb13483caebbe921fd8b2818bfe556d6a` |

The candidate removes four unique High CVEs but does not clear the image: Scout still reports nine unique High CVEs, and the default root-user/outdated-base policies fail. Detailed output is in `evidence/2026-12-15-docker-scout/portainer-*.sarif`. The running 2.45.4 container has a read-write `/var/run/docker.sock` mount and host ports 8000 and 9443 bound to `0.0.0.0`/`::`, making the management plane reachable on every host interface. Do not treat 2.45.5 as cleared; restrict management access through VPN/firewall or loopback plus an SSH tunnel, and choose an upgrade only after reviewing the remaining CVEs.

A fresh Trivy 0.69.0 config scan still reports seven High `DS-0002` findings. Six refer to legacy/alternate Dockerfiles; `apps/frontend/Dockerfile` belongs to a checkout with unrelated local modifications and remains untouched. No runtime identity change was made from these findings without an entrypoint/ownership check.

The safe Compose summary still reports secret **names** in the environment of API, API workers, Excel, Rails, PostgreSQL, Redis, MinIO, MinIO init and ops; it suppresses all values. `check-private-config.py` passes, but the active stack has no file-mounted Compose secrets. Filtered `docker inspect` verified the runtime configuration is stale relative to Compose: API, media sanitizer, notice export, outbox, schedule generation, PostgreSQL, Redis, Excel, Rails, Nginx, ClamAV and Silo/MinIO have `ReadonlyRootfs=false`; most have no capability drop or `no-new-privileges`. Ops console is already non-root/read-only/hardened; scheduler runs as UID 10001 but its root filesystem is writable and it has no capability/security-option restrictions. No container was restarted.

An API `docker scout quickview` attempt was stopped after more than five minutes of indexing while `/tmp` was at 95% usage; it produced no result. The API image remains unverified by Scout, not clean. Do not repeat the large local indexing attempt until a temporary-storage approach with sufficient headroom is chosen.


## 2026-12-15: follow-up of current local runtime, package refresh and Scout

The live local Docker daemon was re-inspected read-only. Compose runtime summary suppresses environment values and reports only sensitive key names. API/workers, Rails, Nginx, Redis, PostgreSQL and Scheduler currently have non-root identities and hardened root filesystems. Excel is `appuser` (UID/GID 1000), but its active container still has a writable root filesystem. Silo/MinIO is UID 0 with writable root filesystem, no capability drop and no `no-new-privileges`; its persistent `/data` volume is root-owned. Silo is documented upstream as a root-default container, and the standard release image's `/data` ownership prevents blindly switching a populated named volume to non-root. No live container was restarted.

Compose source now sets Excel read-only with a 512 MB `/tmp` tmpfs owned by UID/GID 1000 and `HOME`/`TMPDIR=/tmp`; Silo gets a read-only rootfs, 128 MB `/tmp` tmpfs, `cap_drop: ALL`, and `no-new-privileges:true`. Silo stays root until an explicit data-volume ownership migration is designed and rehearsed. These changes are source-only until controlled recreation.

Docker Scout v1.30.0 results for the active local images and follow-up candidates:

| Image reference | Result, High/Critical | Notes |
| --- | ---: | --- |
| Active `milk-security-audit-clamav:debian13-20261207` | 3 entries / 3 unique CVEs | `CVE-2026-136270`, `CVE-2026-148636`, `CVE-2026-84243`. |
| Active `milk-security-audit-scheduler:trixie-20261207` | 5 entries / 3 unique CVEs | Same CVE IDs; glibc entries duplicate across `libc6` and `libc-bin`. |
| Active `milk-security-audit-web:remediated-trixie-20261207` | 5 entries / 3 unique CVEs | Same CVE IDs; glibc entries duplicate across packages. |
| Active `milk-security-audit-excel:remediated-v3` | 3 entries / 3 unique CVEs | Same CVE IDs. |
| Active/follow-up edge image `milk-security-audit-edge:go-firewall-candidate` | 0 entries | This is the image ID currently used by the active Nginx container. |
| Active `milk-security-audit-silo:ws-1.5.0-security-20261207` | 0 entries | CVE scan only; root/write/runtime issues are separate. |
| Active `milk-security-audit-redis:remediated` | 0 entries | CVE scan only. |
| Active `milk-security-audit-postgres:gosu-flat-dockerfile` | 0 entries | CVE scan only. |
| Active `portainer/portainer-ce:2.45.4` | 14 entries / 13 unique CVEs | All High; separate service, Docker socket RW and management ports bound on all interfaces. |
| Rebuilt Scheduler candidate, current apt indexes | 1 entry / 1 unique CVE | `CVE-2026-148636` in Perl 5.40.1-6+deb13u1; no fixed version reported. The previously affected glibc packages updated to `2.41-12+deb13u6`. |
| Rebuilt ClamAV candidate, current apt indexes | 1 entry / 1 unique CVE | `CVE-2026-148636` in Perl; no fixed version reported. |
| API active candidate | no result | Scout indexing timed out at 180 seconds; status is unknown, not clean. |

The clean glibc result was only produced in the candidate images built after APT successfully retrieved current Debian security indexes. During an Excel build, APT could not reach its HTTP mirror but returned success using the base image's stale indexes; Scout reported 12 unique High/Critical CVEs on that resulting image. This proved the previous Dockerfiles could silently finish from stale APT metadata.

All Debian-based application/runtime Dockerfiles now delete old APT lists, require `APT::Update::Error-Mode=any`, retry, and rewrite Debian mirrors to HTTPS. A subsequent local Scheduler build stopped at APT instead of creating an image when the Docker builder could not connect to the HTTPS mirror, including with `--network=host`. This prevents a stale-image success but blocks local rebuild/scan until the builder or CI has network access. The Excel image produced before this fix is stale and must not be published.

Trivy 0.69.0 config on the updated checkout: one High `DS-0002`, `apps/frontend/Dockerfile`. Semgrep `p/security-audit` on `apps/` and `deploy/`: 17 warnings, zero parse errors; all findings are the previously triaged Nginx header/upstream-location patterns. No confirmed exploit was established by these two static scans. The `frontend` file was left untouched due local user changes.

The secret migration writer now stages all secret files under a private root-only temporary directory and atomically renames the completed manifest into place; failures remove the incomplete stage. The migration has not run. Current containers still receive raw environment secrets, which are visible to Docker administrators. The deployment remains blocked on exact-image CVE scans, API Scout status, checked backup restore, and a controlled rollout.


## API archive scan follow-up

Trivy 0.69.0 scanned a `docker save` archive of `milk-local/table-api:security-20261215-refresh` using the existing local database. It reproduced 150 High/Critical package records and 58 unique CVEs, including a setuptools 70.3.0 alert. Runtime inspection found no installed setuptools distribution in `/opt/weasyprint` and found Debian's `python3-setuptools-whl` 78.1.1 wheel in `/usr/share/python-wheels`. The scan did not give a package path for the 70.3.0 match. The discrepancy is unresolved: do not mark it fixed or dismiss it solely from the runtime inspection. The other 57 unique CVEs remain separate findings. Evidence: `evidence/2026-12-15-container-audit/refreshed-images/api-archive-trivy.json.gz`. The temporary image archive was deleted after the scan.


## Refreshed web image: Trivy follow-up

Trivy 0.69.0 scanned `milk-local/table-bsut-by:security-20261215-refresh` with the locally cached vulnerability and Java databases. It reports 50 High package records covering 13 unique CVEs in Debian packages, with no fixed version recorded in this scanner database. The records include util-linux, curl, SQLite, ncurses, systemd and Perl packages. Evidence: `evidence/2026-12-15-container-audit/refreshed-images/web-trivy.json.gz`. The separate Docker Scout process remained active when this report was written; its result is not implied by the Trivy result. Evaluate vendor status and actual attack exposure before choosing remediation; the image has not cleared the security gate.


## API pip removal

The setuptools 70.3.0 record was traced to `/opt/weasyprint/lib/python3.13/site-packages/pip/_vendor/bom.cdx.json`; pip also included the vendored `pkg_resources` directory. API commit `6899c5b` runs `pip check` and uninstalls pip after installing WeasyPrint and Pillow. A candidate image built from that change rendered a PDF as UID 65532 with a read-only root filesystem and all capabilities dropped, and no longer exposed the pip module. Trivy 0.69.0 with the same cached database reported 149 High/Critical package records / 57 unique CVEs; CVE-2025-47273 no longer appeared. Evidence: `evidence/2026-12-15-container-audit/refreshed-images/api-no-pip-trivy.json.gz`. A warning about unavailable HarfBuzz-Subset was emitted during rendering; PDF generation succeeded. The remaining findings prevent declaring this image ready for release.


## Remove Python environment creation tools

API commit `8105b22` purges `python3-venv`, `python3.13-venv`, `python3-pip-whl` and `python3-setuptools-whl` after creating and checking the WeasyPrint environment. The Python interpreter and installed rendering dependencies remain. The rebuilt candidate successfully generated a PDF as UID 65532 on a read-only filesystem with all capabilities dropped. Trivy 0.69.0 using the same cached database reported 143 High/Critical package records and 56 unique CVEs, down from 149 records and 57 unique CVEs; the unique CVE-2026-23949 finding was removed with the unused setuptools wheel. Five other removed package records affect CVEs still present in other Python packages. Evidence: `evidence/2026-12-15-container-audit/refreshed-images/api-no-venv-trivy.json.gz`. The renderer emitted its existing HarfBuzz-Subset warning. The remaining 56 CVEs require review before release.

## API image Trivy follow-up — 2026-12-15

Trivy 0.69.0 scanned local image `milk-security-audit/table-api:security-audit-20261215`, digest `sha256:603727f144e5561a3d0bc72e350a972efcb6666551f029a4e15f7c30d15b1362`. The Debian package results contain 143 HIGH/CRITICAL records (1 Critical, 142 High), 56 unique CVEs. The Critical result is `CVE-2026-6653` in `libxml2 2.12.7+dfsg+really2.9.14-2.1+deb13u3`; Trivy reported no fixed version; Debian marks Trixie `no-dsa` / postponed (minor issue), with a fixed version only in unstable. Do not install a sid library into the stable runtime without an ABI/security review ([Debian Security Tracker](https://security-tracker.debian.org/tracker/CVE-2026-6653)), and none of the 143 records had a `FixedVersion` field. This is package inventory evidence for that digest, not proof that each vulnerable code path is reachable.

Docker Scout did not complete for the API image, but Trivy did return a package scan. These are different tools and results; the Trivy result replaces the earlier statement that API vulnerability status was wholly unknown. Previous API scans refer to other local digests and must not be merged with this result. The JSON file is `/var/tmp/trivy-milk-security-audit_table-api_security-audit-20261215.json`.

The source Dockerfile now uses a fail-closed apt refresh (clears old package indexes, HTTPS mirrors, `APT::Update::Error-Mode=any`, retries). Local BuildKit cannot reach Debian mirrors, so a fresh image from current source could not be built and the candidate above is not evidence that the source change fixes CVEs. Build and scan on a connected CI runner before publishing. Do not label this image remediated.

## Fresh Trivy/Scout and live runtime recheck — 2026-12-15

- Trivy 0.77.0 scanned the active API image digest `sha256:a5ea80685978d6b69bee237d91ac3bcf4bcebe9080827ac2de10962629311c9c`: 153 package-level HIGH/CRITICAL records, 60 unique CVEs, one Critical (`CVE-2026-6653` in libxml2) and 152 High. Four package records across three CVEs have known fixes: libc6/libc-bin → Debian `deb13u6`, libdbus-1-3 → `1.16.6-0+deb13u1`, and setuptools → `78.1.1`. The older Trivy 0.69 database reported no fixed versions for these records. Debian lists Trixie `CVE-2026-6653` as no-DSA/postponed minor; do not use a sid library as a shortcut. See [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-6653).
- Fresh Docker Scout v1.30.0 scans: active scheduler (3 packages/3 CVEs), Rails web (3/3), Excel processor (2/3), and ClamAV signatures (2/3). The shared unique CVEs are `CVE-2026-136270`, `CVE-2026-148636`, `CVE-2026-84243`; the Perl CVE has no known fix in Scout's advisory. Portainer 2.45.4: 10 vulnerable packages, 13 unique High CVEs.
- Trivy 0.77.0 configuration scan found one High `DS-0002` in the independent `apps/frontend/Dockerfile` checkout. No frontend changes were made.
- Read-only inspection of 15 running containers: only ops console currently has read-only rootfs, `cap_drop=ALL`, and no-new-privileges. The other 14 do not, although the current Compose source has hardening. Portainer still has RW Docker socket access and management ports published. No container was recreated.
- Secret migration changes: root-only empty host group requirement (checked at migration and deploy time); root-only rollback backup verification; rejects control characters and oversized secrets; preserves env file ownership through atomic replacement and rollback; handles absent `compose.env` rollback; secret directory is mode `0711` so unrelated host users can traverse known paths but cannot list/read secret files. Migration was not executed.
- Targeted Semgrep security scan: 0 findings, 0 errors. Bandit High/Medium: 0 findings. Compose config parsing, Python AST parse, and `git diff --check` passed. Application tests were not run.

## Compose/runtime secret-scope comparison — 2026-12-15

`docker inspect` of the running project found that multiple unrelated containers hold the same broad set of sensitive environment entries, including database, Redis, JWT, MinIO, Postgres, and admin-seed credentials. This includes the database, Redis, and MinIO containers. No values were printed. The current resolved Compose configuration is narrower for these services (for example, `db` receives `POSTGRES_PASSWORD`, `redis` receives `REDIS_PASSWORD`, and `minio` receives only its root identity/password), so the running container definitions do not match the current source's intended per-service environment. The Compose labels point to the same workspace paths, indicating the containers were created from an older configuration at those paths. This is a confirmed secret-exposure issue through Docker inspection and process environments, not evidence that the container applications themselves logged the values.

The security summary now compares sensitive runtime environment *key names* against the resolved service configuration and reports unexpected keys while suppressing values. It has not been used to recreate containers. Recreate the stack from the reviewed Compose files during an approved maintenance window, then verify the container environment key lists and app health before considering this exposure remediated. A container restart alone retains its old configuration.

The summary now includes Compose's `operations` profile and has a strict `--check-runtime` mode. `deploy/bin/deploy.sh` runs this mode after the rollout and refreshes `ops_console` only if it was already active. The check fails on stale read-only/capability/no-new-privileges/user settings, added capabilities, unexpected sensitive environment keys, or absent default long-running services. Read-only execution against the current stack correctly returned nonzero, identifying the previously recorded drift. No deployment was run.

The local Docker Scout scan of the API candidate did not complete: staging first failed because `/tmp` was a 7.4 GiB tmpfs with only 632 MiB free while Scout was staging the 1.07 GiB image. After removing only abandoned Scout scratch directories, the full scan and the Debian-only scan both failed because Docker Scout could not download `ghcr.io/aquasecurity/trivy-java-db:1` (`PROTOCOL_ERROR`). The scan is unknown, not a pass. Trivy's completed package result remains the available candidate evidence. Use a runner with working GHCR advisory access for the next Scout scan.

## API rebuilt candidate — 2026-12-15

Built a local-only API candidate with digest `sha256:89b12b23b0476f9ad08c0a54f4a66c58456a40c4d6ec4adea01cf96a2d512c43`. Trivy 0.77.0 reports 56 unique HIGH/CRITICAL CVEs (1 Critical, 55 High), with no fixed versions in the scan output. The Critical record is `CVE-2026-6653` in `libxml2-16 2.15.4+dfsg-1+b1`. The image was not pushed or run. Docker Scout's first staging attempt exceeded available `/tmp` space; the retry with `TMPDIR=/var/tmp` timed out after 180 seconds. Scout result remains unknown and is not considered a pass. Trivy JSON: `/var/tmp/trivy-api-proxy-candidate-0.77-20261215.json`.

## Runtime and secret-storage recheck — 2026-12-15

- Direct `docker inspect` of all 15 running project containers found that 14 have `ReadonlyRootfs=false`, no `CapDrop`, and no `no-new-privileges`; only `ops_console` has the three runtime hardening controls. The current Compose configuration requests these controls for services, but the live containers predate the configuration. No container was restarted. Updated `compose-security-summary.py` to show actual `HostConfig` values alongside intended Compose values, avoiding a false inference from config-only output.
- Portainer 2.45.4 is outside the project Compose stack. It publishes TCP 8000 and 9443 on `0.0.0.0` and `::`, mounts `/var/run/docker.sock` read-write, and has a writable root filesystem with no capability drop or no-new-privileges. This grants a compromised Portainer instance a host-control path. No Portainer configuration was changed.
- Trivy 0.77.0 scanned the whole local workspace and reported one High `DS-0002` in `apps/frontend/Dockerfile`. That path is ignored by the infrastructure repository (`apps/*`) and belongs to a separate nested checkout with unrelated local changes. A scoped scan excluding that nested checkout found zero High/Critical infrastructure config findings. Do not attribute this result to the tracked infrastructure checkout.
- `.env` and `.env.local` are mode `0600`; `deploy/generated/compose.env` is mode `0600`; `deploy/generated` is `0700`. Those files still contain raw secret assignments, the file-secret overlay marker is absent, and active containers still store sensitive variables in `Config.Env`. The host `milk-secrets` group (GID 60000) is absent. Non-interactive `sudo` authentication failed, so the group and migration were not created/run. No file values were printed or changed.
- Semgrep `p/security-audit` scanned the three secret/configuration helper scripts (79 applicable rules) with zero findings and no parse errors. Trivy JSON: `/var/tmp/trivy-current-config-20261215.json` and `/var/tmp/trivy-tracked-infra-config-20261215.json`.

### Scheduler candidate Scout follow-up — 2026-12-15

Docker Scout v1.30.0 completed against `milk-security-audit-scheduler:security-followup-20261215`: 132 packages and 30 vulnerability entries before VEX (1 High, 1 Medium, 28 Low). The High entry is `CVE-2026-148636` in Debian `perl-base` 5.40.1-6+deb13u1; Debian's Trixie tracker reports no fixed version and classifies the issue as a minor/no-DSA item ([Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-148636)). The CVE describes quadratic parsing in `CPAN::Meta::YAML`; this scheduler image does not contain that module, and its request handler parses JSON using Python's `json.loads`.

Added a CI helper that checks the candidate image's Perl module search path at scan time and emits a Docker Scout OpenVEX statement scoped to that exact image digest and Debian package version only when the module is absent. Scout loaded the generated statement and its SARIF contained the remaining 29 findings (1 Medium and 28 Low); the High finding was suppressed. This is a scoped `vulnerable_code_not_present` assessment, not a package update or proof about other images. The API candidate remains unscanned by Scout because its GHCR database download failed. Docker's [VEX documentation](https://docs.docker.com/scout/how-tos/create-exceptions-vex/) describes image/package scoping and the `vulnerable_code_not_present` justification.

## Extended local Scout and configuration follow-up — 2026-12-15

These scans used the locally configured Compose image references and the current local image store. They do not assert that any image was published or deployed.

| Image/reference | Docker Scout Critical/High result | Finding summary |
| --- | ---: | --- |
| Scheduler `milk-security-audit-scheduler:trixie-20261207` | 0 Critical / 5 High records | Two unique glibc CVEs (`CVE-2026-136270`, `CVE-2026-84243`; both fixed at `2.41-12+deb13u6`) plus `CVE-2026-148636` in Perl. The package records duplicate the glibc CVEs. |
| Rails web `milk-security-audit-web:remediated-trixie-20261207` | 0 Critical / 5 High records | Same three unique CVEs as the scheduler image. |
| Excel `milk-security-audit-excel:remediated-v3` | 0 Critical / 3 High records | Same three unique CVEs; glibc package records are grouped differently. |
| ClamAV signatures `milk-security-audit-clamav:debian13-20261207` | 0 Critical / 3 High records | Same three unique CVEs. |
| MinIO initializer currently resolved by Compose `milk-security-audit-minio-init:locked-patched-livefeed-v2` | 0 Critical / 19 High | Seven Debian Bookworm packages: krb5 (6 High), glibc (4), OpenSSL (3), util-linux (2), SQLite (2), Perl (1), zlib (1). Fixed versions were available for glibc and util-linux; several other findings had no fix in Scout's database. This configured image is older than the checked-in Trixie initializer Dockerfile. |
| PostgreSQL `milk-security-audit-postgres:gosu-flat-dockerfile` | 0 Critical / 0 High | No vulnerable package detected by this severity-filtered scan. |
| Redis `milk-security-audit-redis:remediated` | 0 Critical / 0 High | No vulnerable package detected by this severity-filtered scan. |
| Edge `milk-security-audit-edge:remediated-v6` | 0 Critical / 0 High | No vulnerable package detected by this severity-filtered scan. |
| Silo/MinIO `milk-security-audit-silo:ws-1.5.0-security-20261207` | 0 Critical / 0 High | No vulnerable package detected by this severity-filtered scan. |
| Portainer `portainer/portainer-ce:2.45.4` | 0 Critical / 14 High | 13 unique High CVEs across 10 packages. Runtime inspection confirms a read/write Docker socket mount and host ports 8000/9443 bound to all interfaces. This is a separate management-plane risk; restrict it to a trusted management network/VPN and plan an upgrade after reviewing its findings. |

### Rebuilt candidates from checked-in Dockerfiles

A Scheduler candidate was rebuilt locally from `apps/scheduler/Dockerfile` with refreshed Trixie indexes; APT installed glibc `2.41-12+deb13u6`. A MinIO initializer candidate was rebuilt locally from `deploy/discovery/MinioInit.Dockerfile` (Trixie base, Go module verification passed). It is 80 MB and its raw Scout scan reports one High `CVE-2026-148636` in Perl. The earlier Compose-selected Bookworm initializer reports 19 High findings. For both new candidates, the runtime module check confirmed `CPAN::Meta::YAML` is absent; Docker Scout loaded the exact-tag/package-version-scoped VEX and the Critical/High gate then passed with no vulnerable package detected. The full Scout SARIF after VEX contains 29 scheduler findings (1 Medium, 28 Low) and 35 MinIO initializer findings (1 Medium, 27 Low, 7 unspecified); VEX did not claim these lower-severity results were fixed. Scheduler imports succeeded in a read-only, network-isolated container; the initializer's `mc --version` and Python syntax checks succeeded under UID 65532 with a read-only root filesystem. No candidate replaced a running container.

The VEX suppresses only the Perl advisory for the inspected image/package. It does not remove Perl, repair a package, suppress glibc findings, or transfer to a different image tag. Full Scout results still contain lower-severity findings. Source references: [CVE-2026-136270](https://scout.docker.com/v/CVE-2026-136270), [CVE-2026-84243](https://scout.docker.com/v/CVE-2026-84243), [CVE-2026-148636](https://security-tracker.debian.org/tracker/CVE-2026-148636).

### Static configuration and runtime settings

Trivy 0.77.0 scanned 13 configuration targets and found one High `DS-0002` (`Image user should not be 'root'`) in the local `apps/frontend/Dockerfile`. That path is ignored/untracked in this repository and belongs to a separate local frontend checkout; it was left unchanged. The active Compose web service is the Rails image. Semgrep 1.188.0 scanned 129 tracked source files with 161 `p/security-audit` rules: 17 findings remain, all in `deploy/edge/nginx.conf` (14 header-inheritance warnings in explicit error locations, 2 proxy-variable warnings resolved only to fixed internal upstreams, and 1 `internal` warning on the intentionally routable management location). The prior Python XML parser warning in `tools/timetable_source_index.py` was remediated using `defusedxml` with DTD rejection. Focused tests cover valid `pdftotext` XML and DTD rejection.

The read-only runtime gate inspected 14 running Compose services and failed with 58 runtime drift findings: 13 have writable root filesystems, no configured capability drop, and no `no-new-privileges`; 8 have a runtime user mismatch; 11 expose extra sensitive environment-variable names beyond current Compose. Only `ops_console` currently satisfies the read-only/capability/no-new-privileges baseline. Environment values were suppressed. Portainer is outside this Compose check and is recorded separately above. No container was restarted.

### Secret files and Gitleaks

All four checked local env files are mode `0600`; `deploy/generated` is mode `0700`; Git ignores the env files and generated directory. The Gitleaks 8.30.1 history scan covered 1,297 commits and reported four `generic-api-key` matches; a scan of the tracked HEAD tree reported six matches, all in release manifests or the historical design/test-vector paths. Manual triage found no confirmed live credential among these matches; the cryptographic fixture is public test-vector material. No secret values were printed. This does not prove credentials were never exposed through another repository or channel.

The Compose file-secret overlay remains inactive: host group `milk-secrets` (GID 60000) is absent, `deploy/generated/secrets` does not exist, and this session has no non-interactive sudo. Runtime containers still retain secret environment values until a controlled file-secret migration and container recreation. The private-config checker now rejects group/other-writable `deploy/generated`, preventing replacement of its protected secret subdirectory. Its focused tests pass. Do not treat on-disk `0600` permissions alone as remediation of Docker-inspect visibility.

The API Docker Scout scan did not complete because its Java database download failed. A separate Trivy scan of the active API image has since completed; see the fresh follow-up at the end of this report. Scout remains unknown.

### Docker Scout image policy checks — 2026-12-15

`docker scout policy` evaluated the active Portainer image and the local MinIO initializer candidate. Portainer policy status is **FAILED** (4/7 policies met, health score C/61%): it runs as root, has 10 fixable High package findings, and uses a stale `portainer/base:latest` digest. The MinIO candidate passes the no-fixable-High/Critical and no-outdated-base policies, but overall policy status is **FAILED** (5/7, health score B/78%) because Scout flags copyleft-licensed packages in the Debian OS layer and the local `--load` image lacks an SPDX SBOM attestation. These are license/supply-chain findings, separate from its CVE gate; review the applicable Debian package licenses and ensure the release builder attaches required SBOM/provenance attestations before publishing.


## Latest follow-up — API image scan and local hardening

Trivy 0.77.0 completed a fresh scan of the active local API image using the refreshed vulnerability and Java databases. It reported **153 package/CVE records across 60 unique CVEs: 1 Critical and 152 High**. Critical `CVE-2026-6653` affects `libxml2`; Trivy reports no fixed version for the installed package. Findings also include ImageMagick, Python runtime, ClamAV and OS packages. The report is stored at `/var/tmp/trivy-api-followup-20261215.json`; this is a scan of the active local image, not proof that the source tree or a newly built image has the same inventory. Docker Scout's API result remains unknown because its Java database download failed.

The earlier refreshed API candidate scan reported 150 package records / 58 unique High/Critical CVEs. Treat both scans as release blockers; do not publish or deploy the API image as security-cleared. Next remediation should prioritize rebuilding from current Debian security indexes, removing unused packages and scanners from the API runtime where possible, then rescanning the candidate and reviewing unresolved CVEs individually. The `libxml2` Critical needs an upstream fixed package or a documented, evidence-based exception; no VEX was applied to the API.

The local security pass also added a `deploy/generated` parent-directory permission check to the private-config preflight and a focused regression test. The `pdftotext` XML parser now uses `defusedxml` with DTD/entity processing disabled; focused tests cover valid input and DTD rejection. These source changes have not been deployed. GitHub Actions was not queried or run, per the account restriction noted by the user.

## Latest static and Portainer follow-up — 2026-12-15

Semgrep 1.188.0 scanned 202 tracked files using 161 `p/security-audit` rules and reported 18 findings with no scan errors: 17 Nginx findings previously reviewed as explicit error-location header inheritance, proxy variables resolving only to fixed internal upstreams, and the intentionally reachable management location; one XML-parser warning in `docs/presentations/build_schedule_presentation.py` is a false positive because this tool writes XML and imports only `xml.sax.saxutils.escape`—it does not parse XML. The parser in `tools/timetable_source_index.py` is defused and its DTD rejection test passes. Trivy 0.77.0 scanned 13 configuration targets and reproduced one High `DS-0002` in the separate untracked `apps/frontend/Dockerfile`; it is outside this tracked deployment checkout.

Docker Scout rescanned Portainer CE 2.45.4: 14 SARIF entries / 13 unique High CVEs, 10 vulnerable packages. The policy fails (4/7, C/61%): root user, 10 fixable High findings, and stale `portainer/base:latest`. Runtime inspection shows the container is not Compose-managed, runs as root, has writable rootfs and no capability drop or `no-new-privileges`; it mounts `/var/run/docker.sock` read/write and publishes 8000/9443 on all host interfaces. Registry scan of 2.45.5 found 9 unique High CVEs, and its policy also fails (4/7, C/61%) with 6 fixable Highs, root execution, and a stale base; `3.2.0` was not available under the queried `portainer/portainer-ce:3.2.0` tag. No Portainer upgrade or configuration change was made. Until a validated replacement is chosen, restrict management ports at the host firewall/VPN and do not expose them publicly.

Source review found an ownership gap in the opt-in secret migration: the checkout user owned `deploy/generated` and could replace its secret child directory. The migration now sets that parent to root-owned `0755`, the secret directory to root:`milk-secrets` `0711`, and preserves `0440` root/group-owned secret files; the checker validates the new layout. Focused tests pass. This source change is not active until migration and a controlled service recreation, both still pending.

The migration now includes repository-relative path components in every rollback backup name and tests the configured paths for uniqueness. It validates the generated secret layout before accepting migration. The on-host migration remains unrun.

## Final follow-up — image candidate, nested SAST, and host file permissions

Trivy 0.77.0 rescanned the active API image and a fresh local candidate built from the current API Dockerfile. Active image: 153 High/Critical package records, 60 unique CVEs (1 unique Critical). Candidate `milk-security-audit-api:proxy-build-20261215`, digest `sha256:89b12b23b0476f9ad08c0a54f4a66c58456a40c4d6ec4adea01cf96a2d512c43`: 150 package records, 56 unique CVEs (1 unique Critical, `CVE-2026-6653` in `libxml2`). The candidate removes `CVE-2025-47273`, `CVE-2026-136270`, `CVE-2026-143951`, and `CVE-2026-23949` relative to the active image; no new High/Critical IDs were introduced. Trivy reports no fixed-version tuples remaining in this candidate scan. A third-party SBOM warning appeared, so verify package inventory independently before release. The image remains blocked; it was not published or deployed. Evidence is stored in `evidence/2026-12-15-followup/trivy-api-candidate-proxy-build.json.gz`.

Fresh Semgrep 1.188.0 scans covered the nested checkouts: API 1,175 tracked files / 0 findings; Excel 80 / 1 warning; Rails web 503 / 0; frontend 131 / 0. The Excel warning is `app.run(host="0.0.0.0")`; the active `excel_processor` has no published host port and only joins the project discovery network, so the bind is required for peer-container traffic. Each scan completed without scanner errors. The report files are in the follow-up evidence directory.

Gitleaks 8.30.1 history scans were clean for the API checkout (149 commits), Rails web (699), and frontend (65). The Excel checkout had one `generic-api-key` match in `LIVE_UPLOAD_VERIFICATION_2026-10-28.md:13`, both in current files and history; the matched values are public Docker image repository/tag metadata, not credentials. The current API scan was clean. `.env.test` is tracked in the API Git repository; Gitleaks found no secret there, but replace it with a checked-in example before transferring the repository unless its test-only contents are intentionally required.

A host-permission audit found 821 directories and 3,540 files under `apps/` writable by group or other users, including API `.env.local`, `.env.test`, and Rails `config/master.key` at mode `0666`. I removed group/other write bits throughout the app checkouts and tracked infrastructure files, set those credential files to `0600`, and set checked-in example env files to `0644`. Owner access and executable bits were preserved; no file contents changed. Follow-up scan found no group/other-writable regular files or directories under `apps/`; all tracked infrastructure files also pass. The final local permission check found zero group/other-writable regular files or directories under `apps/` (29,813 regular files and 3,004 directories checked). The 24 `0777` entries observed by an earlier `lstat` pass were symlinks; symlink mode bits do not grant access on Linux. The five local `.git` directories are mode `0700` and their index files mode `0600`. A later Git command under a permissive umask can recreate an index with broader mode bits, so reapply owner-only `.git` permissions if Git is run again.


### Secret-overlay enforcement and fresh scanner recheck — 2026-12-15

- Strengthened `deploy/bin/migrate-env-secrets.py`: before accepting a migration, it now validates the fully resolved Compose model against the exact secret manifest and per-service allowlist. It rejects missing/excess mounts, wrong source paths, missing or extra `*_FILE` mappings, secret mounts on unrelated services, and unmounted secret file references in commands/healthchecks. This prevents a migration from removing credentials from env files while leaving a service unable to read its secret or granting workloads excess secret access.
- The real `--profile operations` Compose model passed that validator: 15 services and 13 file-secret definitions. The check found no nonempty raw credential values in the resolved service environments. This is a non-mutating source/overlay check; the host migration marker is still absent, the secret directory is not present, and the dedicated host group is absent. Runtime containers were not changed.
- Regression tests cover complete least-privilege mounts, a missing mount, a bad file mapping, unexpected service mounts, and a missing Redis secret-file consumer. Eight focused tests pass; Python compilation and the private-config permission checker pass. Semgrep 1.188.0 scanned the three deployment security helpers with 79 rules, zero findings, and zero scan errors. Evidence: `evidence/2026-12-15-followup/semgrep-secret-overlay.json.gz` and `current-security-followup.json`.
- Fresh Docker Scout on Portainer CE 2.45.4 reports 14 High vulnerability records across 10 packages, representing 13 unique CVEs. This confirms the existing Portainer image remains uncleared. The active API-candidate Scout scan again failed while fetching `trivy-java-db` from GHCR (`PROTOCOL_ERROR`); its status is unknown. The independent Trivy candidate evidence still reports 56 unique High/Critical CVEs, including one Critical.
- A current runtime comparison still fails with 58 hardening/environment drift findings across 14 running Compose services. Portainer remains root-run, has a writable root filesystem and Docker socket, and publishes 8000/9443 on all host interfaces. No GitHub Actions request was made, and no container was restarted.


### External-container security coverage — 2026-12-15

The strict runtime summary now inspects running containers outside the target Compose project without retrieving environment values. It flags read-write Docker socket mounts in both Compose-managed and unmanaged containers, Portainer root/writable-root/capability/no-new-privileges settings, public Portainer management ports, and public exposure of common database/control-plane ports in unmanaged containers. Unit tests cover Portainer, project exclusions, loopback binding, and a public Redis port.

The live strict check now reports 65 findings: 58 existing Compose/runtime drift findings plus 7 Portainer findings. Portainer has a read-write Docker socket, runs as root with writable rootfs, does not drop capabilities or enable no-new-privileges, and exposes ports 8000 and 9443 on all interfaces. Docker Scout recommendations returned no tag recommendations for 2.45.4. No containers were changed.

Semgrep 1.188.0 scanned the updated security helpers with 79 rules: zero findings and zero scan errors; 12 focused tests pass. Docker Scout's API candidate scan remains incomplete due GHCR Java DB `PROTOCOL_ERROR`. Evidence is in `evidence/2026-12-15-followup/semgrep-deploy-security.json.gz` and `current-security-followup.json`.


### Portainer candidate and release check — 2026-12-15

Docker Scout rescanned the local Portainer CE 2.45.5 candidate: 10 High vulnerability records across 7 packages, representing 9 unique CVEs. Compared with 2.45.4's 13 unique CVEs, this candidate removes four unique findings, but it still has High findings and does not pass the security gate. The registry returned `MANIFEST_UNKNOWN` for `portainer/portainer-ce:3.1.0`; no result is available for that tag. Scout's recommendation output had no base-image tag suggestions. The official Portainer release page lists 2.45.5 LTS, but the candidate was not deployed. Portainer's upgrade documentation recommends backing up its configuration before an update, so no in-place extension update was attempted. See [the official 2.45.5 LTS release](https://github.com/portainer/portainer/releases/tag/2.45.5) and [Portainer's Docker upgrade instructions](https://docs.portainer.io/start/upgrade/docker).


### Final local recheck — 2026-12-15

The Excel processor production entrypoint was changed from Flask's development server to pinned Gunicorn: one `gthread` worker, four threads, bounded keepalive/timeouts, and one Redis consumer started after worker initialization. Candidate image `milk-security-audit-excel:gunicorn-fix-20261215` was built locally (digest `sha256:c5301daf8a76f38d7aaa94d969763c98b80fed4d58ce74c1447b8bfb7cb7c900`). An isolated startup/health smoke check behaved as expected; it returned 503 because the test network deliberately had no database or Redis. Semgrep 1.188.0 scanned the updated Excel checkout (81 tracked files) with zero findings. Docker Scout still reports one High `CVE-2026-148636` in Debian Perl without a fixed version, so the candidate is not cleared for release. The active container was not replaced.

The latest infrastructure Semgrep result is 18 findings with zero scanner errors: 17 reviewed Nginx configuration signals and one false positive for a document-generation script that writes XML but does not parse it. Brakeman 8.0.6 reported zero Rails warnings. Trivy configuration scan reported one High `DS-0002` in the separate ignored Vite `apps/frontend/Dockerfile`; the active frontend service is Rails. The API candidate remains blocked by Trivy's 56 unique High/Critical CVEs, including Critical `CVE-2026-6653`; Docker Scout could not finish because the GHCR Java database request failed with `PROTOCOL_ERROR`.

Evidence for these exact outputs is in [the final follow-up bundle](evidence/2026-12-15-final-followup/README.md). No GitHub Actions account was accessed, no images were pushed, and no running container was recreated. Existing runtime drift, Portainer exposure, and inactive file-secret migration remain release blockers.


Final verification details: the Excel processor's full unittest suite passed **139 tests** inside the candidate image in a network-disabled container with source mounted read-only. Deployment security helper suites passed **11 tests**; Compose parsing, the private-config checker, changed-helper Python compilation, and `git diff --check` passed. A read-only idle sample of the existing Rails `schedule_web` container at three 15-second intervals showed 22 aggregate descriptors each time and 6 in the Ruby server process. This short 30-second sample does not rule out a long-duration descriptor leak.


### Docker Scout VEX digest matching and Excel pipeline — 2026-12-15

An end-to-end check exposed that Docker Scout 1.30.0 loaded a tag-based VEX document but did not apply it to a repository-tagged image with an attested SBOM. Docker's current guidance says Scout matches such statements by the image digest. Updated `deploy/bin/create-perl-vex.py` and the Excel repository copy to inspect the local image ID and use a digest-based Docker PURL. Re-tested the CI-style Excel and Scheduler repository tags: Scout loaded each statement and reported no High/Critical package findings. The Perl package remains in the image; the statement only applies to `CVE-2026-148636` after verifying the affected `CPAN::Meta::YAML` module is absent. The [Docker VEX guidance](https://docs.docker.com/learn/content/document-vulnerabilities-that-dont-affect-your-app/) describes digest matching for attested SBOMs.

Updated the Excel repository workflow to generate the digest-scoped VEX, pass it to Scout, run Trivy Dockerfile configuration checks, and upload Semgrep, Trivy, and Scout SARIF. Local `actionlint` passed; the Excel Dockerfile Trivy scan found zero High/Critical findings; the VEX helper passed targeted Semgrep (79 rules) and Bandit High severity. No hosted workflow was accessed or run.


### Current Debian service candidate scans — 2026-12-15

Rebuilt local, unpublished Rails web and ClamAV signatures candidates from the current Dockerfiles after Debian HTTPS package indexes became reachable. Both installed glibc `2.41-12+deb13u6`, which addresses the earlier fixed glibc advisories in these packages. Trivy 0.77.0 reported 13 unique High CVEs and zero Criticals in the Rails candidate, with no fixed versions in its report. The ClamAV candidate has 20 unique High/Critical CVEs (1 Critical, 19 High), including `CVE-2026-6653`; it is not cleared. Docker Scout could not complete the Rails candidate scan: after indexing stalled, the GHCR `trivy-java-db` request failed with `PROTOCOL_ERROR`. No Scout result is claimed for the ClamAV candidate. The images were not pushed or deployed. Candidate digests and compressed Trivy evidence are in [the follow-up bundle](evidence/2026-12-15-final-followup/README.md).

The current active stack still uses the previous image references. No running container was restarted.

## Portainer Docker Scout follow-up — 2026-12-16

Docker Scout 1.30.0 scanned the locally cached active Portainer 2.45.4 image and a local 2.45.5 candidate. The active image produced 14 High records / 13 unique CVEs; the candidate produced 10 High records / 9 unique CVEs. Four IDs disappeared in the candidate scan, but nine High CVEs remain, so it is not cleared. Evidence is in `evidence/2026-12-15-final-followup/scout-portainer-active-control.sarif` and `scout-portainer-candidate-2455.sarif`. No Portainer container or volume was modified.

The active Portainer container still mounts the Docker socket read-write and publishes management ports on all interfaces. Updating the image alone would not address this runtime configuration. Restrict the management endpoint at the host firewall/VPN and plan a backed-up recreation with a socket proxy or removal if Portainer is not required; do not use the 2.45.5 candidate as a clean-security release.
