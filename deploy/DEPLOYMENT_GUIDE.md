# Milk Schedule deployment guide

> **Security update, 2026-12-08:** the security-remediated stack is running and has been smoke-tested on the local workstation only. Its images have not been published as a coherent release, and the changed sources span multiple uncommitted repositories. The published 2026-12-04 images described below do **not** include this security update. Do not use them expecting these fixes. The commands below for an existing server remain historical until a new release is built, published, verified and rehearsed against that server's backups.

## Local security-update deployment

The existing local project is `milk_schedule_empty_20261028_excel_upload_fix`, available at http://localhost/. It uses existing local data and credentials. The security audit deployed these image IDs; IDs are local Docker image IDs, not registry digests:

| Service | Local image ID (SHA-256) |
| --- | --- |
| API and API workers | `a5ea80685978d6b69bee237d91ac3bcf4bcebe9080827ac2de10962629311c9c` |
| Rails web | `dc109465b6278cb1052ed2c31d5dda3953b36ddeb5e8d88bf15417872b9e978e` |
| Edge | `0b4e37ffb8c4aa6073a22f6aa42485567ffffc02914b0fc83f995f0a45f10e6f` |
| Excel processor | `5c36fbb40238a58097ef653312898aa7c91bd80ab2af5c0fdd9e2e07d513150d` |
| Scheduler | `8d05040460e96ee77a90e0561fbe28aee4f620913141430ed047a18cc1fe664d` |
| PostgreSQL | `f7b97029cba8cf1f4e73b8e39e33e942c4808a5d0abbc984a847acffef58178a` |
| Redis | `4a3e2d0aee89cb94c1ac8957f0667f533acd765156a60b45cfc64cea545a2f29` |
| S3 storage | `3d484d4cb90606e7893bdb5ced7d36b4926c612e7ba7dd955b99c2289a82894a` |
| ClamAV updater | `2f447cc1d95573c64ec4f3d06e79f0ea9c8918df5f803a2e17c9213efe59ca2c` |

The local `.excel-upload.compose.yml` override can supersede `.env.local`; tags can also be moved to a different image. Inspect the running containers and effective configuration before any recreation:

```bash
./deploy/bin/compose.sh config --quiet
./deploy/bin/compose.sh config --images
./deploy/bin/compose.sh ps -a
docker inspect --format '{{.Name}} {{.Config.Image}} {{.Image}}' \
  api_geteway excel_processor postgres redis hanami_minio milk_schedule_scheduler
curl -fsS -o /dev/null -w 'HTTP %{http_code}\n' http://localhost/
./deploy/bin/compose.sh exec -T api_geteway curl -fsS http://127.0.0.1:2300/readyz
./deploy/bin/compose.sh exec -T schedule_web curl -fsS http://127.0.0.1:3000/readyz
./deploy/bin/compose.sh exec -T nginx nginx -t
./deploy/bin/compose.sh exec -T clamav_signatures sh /opt/antivirus/check-signatures.sh
```

The current working trees were also rebuilt on 2026-12-08 into **local candidate images**, without replacing the running containers:

```bash
IMAGE_NAMESPACE=milk-local IMAGE_TAG=security-20261208 docker compose -f compose.build.yml build \
  api_geteway schedule_web excel_processor scheduler redis db clamav_signatures nginx minio_init
docker images 'milk-local/*' --format '{{.Repository}}:{{.Tag}} {{.ID}}'
```

All nine builds succeeded. Basic checks confirmed API and web bundle dependencies, API JSON and PDF renderer versions, the OOXML sanitizer file, and Excel imports. These candidates are built from uncommitted working trees and have not yet been tested as a complete deployed stack or published. Rebuilding later may produce different images because package repositories change. The SILO server image is a separate build and is not included in the command above. Do not select these candidates for a server solely on the basis of these checks.

If Docker access requires elevation, run the Docker and Compose commands with `sudo`. A running container can be started again with `./deploy/bin/compose.sh start`; this retains its existing image. Do not run `deploy.sh` or `compose up` expecting to retain these images without first verifying every effective selector and override: those commands can pull or recreate containers. Do not remove volumes or seed an existing database. Signature health is separate from service health; a failed freshness check requires resolving the updater/CDN issue.

For a server release, first commit the intended source changes in each repository, build and functionally test every changed image, publish them under new immutable release tags, record and verify registry digests, and update the selectors in this guide. Rehearse database and object-storage restoration and the update against a copy of the server's actual data before cutover. See the backup procedure in section 3. The security worklog records unresolved findings and test limitations; successful readiness checks do not resolve those findings.

> **Release candidate, 2026-12-04:** the React administrator and scoped access release images are published as `xjensu/table-api:2026-12-04-session-hardening-1` and `xjensu/table-bsut-by:2026-12-04-admin-scoped-1`. The API suite previously passed with 375 examples, 0 failures and 1 pending. Production rollout remains blocked until the production PostgreSQL and MinIO backups have been restored and verified in an isolated environment, and the cutover and rollback plan is ready. Section 2 has the candidate image selectors; section 1 describes the previous fresh installation. See [the release handoff](RELEASE_HANDOFF_2026-12-04.md) for the exact source revisions, registry digests, ten migrations and remaining gates.

This guide covers only two routine operations: a fresh installation and an update that keeps the existing database, files, credentials and project settings. Use the infrastructure repository and its `deploy/bin/compose.sh` wrapper so local Compose overrides are loaded consistently.

## 1. Fresh installation

Use a new checkout and a unique `COMPOSE_PROJECT_NAME`. This path initializes an empty database and storage. Do not use it to update an installation whose data must be kept.

### Requirements and checkout

Use a Linux server with Docker Engine, Docker Compose plugin, Git, Python 3, `iproute2` and `iptables`. The host firewall setup expects Docker's iptables backend and `DOCKER-USER` chain. Ensure ports 80 and 9000 are available on the intended interfaces.

```bash
git clone --branch main <infrastructure-repository-url> milk_schedule
cd milk_schedule
python3 deploy/bin/init-env.py
python3 deploy/bin/check-private-config.py
```

The initializer creates private configuration files with mode `0600` and fresh random credentials; it keeps existing files unchanged. Edit `.env.local` privately. Keep the default internal service hostnames (`db`, `redis`, `minio`, `api_geteway`, `scheduler`). Set a unique project name, administrator email, browser origin, and network settings for this host. Do not reuse credentials with an old database volume. The permission check rejects group- or world-accessible files, symlinks, and group- or world-writable directories within the checkout that contain these files. If needed, run `chmod 600` on private files and `chmod go-w` on those directories. `deploy.sh` runs the check automatically; run it explicitly before manual Compose operations.

For a shareable service and runtime security overview, run `python3 deploy/bin/compose-security-summary.py`. It reports identities, hardening flags, ports, and sensitive environment **key names** only; it suppresses values. Its strict runtime check also inspects unmanaged containers for Docker socket mounts and public database/control-plane ports, including Portainer. Never share the output of `docker compose config` without `--quiet`, `docker inspect` without a selective format, or process environment dumps: Compose environment values are retrievable by Docker administrators.

PostgreSQL, Redis and the bucket initializer receive only their required settings. Rails, the Excel worker and the object-storage server blank several unrelated credentials while retaining their own settings. API-backed workers still use `.env.local` and need further credential separation. PostgreSQL and Redis now receive an explicit environment allowlist: if an existing installation relies on extra image-specific settings such as `PGDATA` or `POSTGRES_INITDB_ARGS`, add and test those settings explicitly before switching. The bucket initializer also has an explicit allowlist; installations using custom CA or proxy settings must add and test those settings explicitly. Docker Compose environment variables can be read through Docker inspection and by sufficiently privileged host users: restrict Docker socket access, avoid posting `docker inspect` or full `compose config` output, and keep encrypted backups of credentials and recovery keys separately from application data. Never bake credentials into images. A permissions check does not protect a compromised Docker host or replace a secret manager.

The API and Rails services run as UID/GID 65532 with a read-only root filesystem, dropped capabilities and `no-new-privileges`; the scheduler is similarly restricted, and the Excel worker drops capabilities and uses `no-new-privileges`. The API and web temporary storage limits are configurable with `API_TMPFS_SIZE` and `WEB_TMPFS_SIZE`; tmpfs consumes memory as it is used, so size it for concurrent uploads and available RAM. API access events go to container stdout and therefore follow Docker's configured log rotation instead of the previous in-container `log/access.json` path. Configure and test external log collection and retention before adopting this change. These settings apply only after the containers are recreated with a verified release; see the security report for tested image versions and remaining checks.

The image fields are the release selectors. Use the versions currently recorded in `.env.example`, and confirm the complete list before continuing:

```bash
grep -E '^(COMPOSE_PROJECT_NAME|IMAGE_TAG|WEB_IMAGE|API_IMAGE|EDGE_IMAGE|MINIO_IMAGE|MINIO_INIT_IMAGE|EXCEL_IMAGE|REDIS_IMAGE|POSTGRES_IMAGE|CLAMAV_IMAGE)=' .env.local
python3 deploy/bin/prepare-discovery.py
sudo ./deploy/bin/compose.sh config --quiet
sudo ./deploy/bin/compose.sh config --services
sudo ./deploy/bin/compose.sh config --images
sudo ./deploy/bin/compose.sh pull
```

If the registry requires authentication, run `sudo docker login` interactively, then repeat the pull. Do not put registry credentials in `.env.local` or in this guide.

### Start storage and initialize the database

```bash
sudo ./deploy/bin/compose.sh up -d --no-build --wait --wait-timeout 180 db redis minio scheduler
sudo ./deploy/bin/compose.sh up -d --no-build minio_init
init_id=$(sudo ./deploy/bin/compose.sh ps -a -q minio_init)
test -n "$init_id" && test "$(sudo docker wait "$init_id")" = 0
sudo ./deploy/bin/db.sh migrate
sudo ./deploy/bin/db.sh seed
sudo ./deploy/bin/db.sh version
```

`minio_init` is a one-shot job and should exit with status 0. Seeding creates the initial administrator and shared lookup rows; it does not populate university schedules or groups.

### Start the application and host integration

```bash
sudo ./deploy/bin/compose.sh up -d --no-build --wait --wait-timeout 300
sudo python3 deploy/bin/install-project-firewall.py
sudo python3 deploy/bin/install-recovery.py
sudo python3 deploy/bin/install-signature-refresh.py
sudo ./deploy/bin/compose.sh ps -a
sudo ./deploy/bin/compose.sh exec -T api_geteway curl -fsS http://127.0.0.1:2300/readyz
sudo ./deploy/bin/compose.sh exec -T schedule_web curl -fsS http://127.0.0.1:3000/readyz
curl -fsS -o /dev/null -w 'HTTP %{http_code}\n' http://localhost/
```

MinIO joins the internal `discovery` network and a dedicated `s3_ingress` bridge for its LAN-published S3 endpoint. The S3 bridge disables IP masquerading, so it does not provide general outbound access. Run the firewall installer after Compose creates both networks and after any network change; verify `docker port hanami_minio` reports the configured LAN address and port 9000.

When the firewall installer runs without root or passwordless `sudo`, it uses the static Go helper included in the selected edge image. That path mounts only generated network and container-address JSON files read-only and grants `NET_ADMIN` only to the temporary helper container. Select an edge image that includes `/usr/local/bin/project-firewall`; the root and `sudo` paths continue to use the host Python helper.

Both readiness endpoints should succeed and the public route should return HTTP 200. Inspect `sudo ./deploy/bin/compose.sh logs --tail=100` if any service is unhealthy. Complete administrator sign-in using `SEED_ADMIN_EMAIL` and `SEED_ADMIN_PASSWORD` from the private configuration.

## 2. Update an existing installation to the 2026-12-04 release

The release archive was built from infrastructure commit `0a1c64e`, frontend `f033dda` and API `e0a1b86`. Its integrity can be checked with the accompanying SHA-256 file. In the extracted archive, `RELEASE.json` describes the exact image set and `deploy/bin/verify-release.py` checks the effective Compose configuration and resolves every registry image.

**Before cutover:** confirm that the backups come from the server being updated. Record PostgreSQL and MinIO backup locations, credentials and encryption keys, and successfully restore both into an isolated environment. On the workstation `xjensu`, project `milk_schedule_empty_20261028_excel_upload_fix`, the 2026-12-04 backup passed an isolated restore; this does not establish recovery of any other server. See [the rehearsal report](../docs/production/backup-restore-rehearsal-2026-12-04.md) when available. Create a fresh, coordinated backup for the actual cutover so that database rows and object storage correspond to the same recovery point. Confirm the rollback procedure and maintenance window before continuing.

Use the existing deployment's project name, data volumes and secrets. Stage the release archive in a separate directory; copy the server's private `.env.local` and any required private ops configuration to the staged directory using secure permissions. Never copy workstation credentials to a server. Preserve the host-specific generated network configuration or run `python3 deploy/bin/prepare-discovery.py` on the target host after configuring `.env.local`. Do not stage a workstation-only `.excel-upload.compose.yml` override: it takes precedence over image selectors. Redis uses the bind mount `./storage/redis_data`, so the staged directory must resolve that path to the existing Redis data directory before Redis can ever be recreated. Verify the resolved host path, rather than silently creating an empty directory.

Opt-in security builds are available through `compose.build.yml` as `${IMAGE_NAMESPACE}/table-redis:${IMAGE_TAG}` and `${IMAGE_NAMESPACE}/table-postgres:${IMAGE_TAG}`. Build, scan, publish and verify immutable digests before selecting them with `REDIS_IMAGE` and `POSTGRES_IMAGE`; they are not part of the existing 2026-12-04 release. Rehearse changes against restored copies of the actual data and retain tested rollbacks before recreating either service. The Compose defaults are unchanged until a published release is selected. The PostgreSQL candidate replaces the inherited `gosu` executable but retains the original PostgreSQL and pgRouting binaries and base layers; see the security worklog for the Scout layer-scanning limitation and remaining risks.

An optional `${IMAGE_NAMESPACE}/table-clamav-signatures:${IMAGE_TAG}` build updates system packages while retaining the pinned ClamAV image and its signature databases. Build, scan, publish and verify its digest before selecting it with `CLAMAV_IMAGE`; it is not published or enabled by default. Rehearse the updater against a copy of the signature volume and verify signature freshness, scanning and rollback before recreating the service. This image update does not refresh stale signatures or replace the separate official seed-image verification workflow.

The updated MinIO init script preserves an explicit HTTPS endpoint. Compose bind-mounts this script, so changing the active checkout affects future init runs even when the image is unchanged. For credentials containing URL-special characters it temporarily stores an `mc` configuration with restrictive permissions under `/dev/shm` and removes it on normal completion, handled failure or SIGTERM. Confirm that the container has private, writable `/dev/shm`, appropriate swap and process isolation, and trusted server certificates before deployment; SIGKILL or system failure can leave the temporary configuration until the container is removed. Rehearse against an isolated storage copy and do not treat the client update as a MinIO server security update.

Recovery and signature-refresh systemd timers are named and configured for a specific checkout path. During cutover, stop the old checkout's recovery timer so it cannot restart old-version writers. After successfully switching the active checkout, update the recovery and signature-refresh timers to use the new path and remove or disable the old timers; verify the active units and logs. Reapply the host firewall policy for the active checkout if its generated network settings change.

Set these exact selectors in the staged `.env.local` without replacing its other settings:

```dotenv
IMAGE_TAG=2026-10-12-1
WEB_IMAGE=xjensu/table-bsut-by:2026-12-04-admin-scoped-1
API_IMAGE=xjensu/table-api:2026-12-04-session-hardening-1
EXCEL_IMAGE=xjensu/excel-processor:2026-11-03-planner-groups-compact-1
EDGE_IMAGE=xjensu/table-edge:2026-10-28-1
MINIO_INIT_IMAGE=xjensu/table-minio-init:2026-10-17-1
```

In the staged directory, confirm that `deploy/generated/compose.env` exists, then verify the actual image set and pull it:

```bash
sudo ./deploy/bin/compose.sh config --quiet
sudo python3 deploy/bin/verify-release.py
sudo ./deploy/bin/compose.sh pull
```

The expected registry index digests for the release images are `sha256:3bdd8440cc4c01d7161d6827f8fa47c7e49534358a4b2617a8d0e5843acdf1b0` for API and `sha256:fe6e260910f5d649b6b25739ddfcf2c1703b4a590dddf0c9b0b9b3fd44103c49` for web. Confirm the verifier prints these values. It resolves current tags but does not compare them with expected digests automatically; a mismatch stops the update.

### Cutover and migration

Prevent all user and worker writes for the maintenance window. Old and new application versions have not been validated running together. From the **current** deployment directory, stop ingress and application writers while preserving database, Redis, MinIO and volumes:

```bash
sudo ./deploy/bin/compose.sh stop nginx schedule_web api_geteway ops_console \
  outbox_relay media_sanitizer notice_export_worker schedule_generation_worker excel_processor
```

Ensure no additional replicas or external writers remain. From the **staged release** directory, with the same project name and volumes, migrate using the new API image:

```bash
sudo ./deploy/bin/db.sh migrate
sudo ./deploy/bin/db.sh version
```

The current schema must include `20261204130000_fix_excel_file_timestamp_defaults` and every preceding migration. The release includes ten migrations listed in [the release handoff](RELEASE_HANDOFF_2026-12-04.md). The session-version migration invalidates existing logins; users must sign in again. Do not run seeds for an existing database.

Start the new API, confirm readiness, then start web and the workers. Include `ops_console` only if the operations profile is in use:

```bash
sudo ./deploy/bin/compose.sh up -d --no-deps --wait --wait-timeout 240 api_geteway
sudo ./deploy/bin/compose.sh exec -T api_geteway curl -fsS http://127.0.0.1:2300/readyz
sudo ./deploy/bin/compose.sh up -d --no-deps --wait --wait-timeout 300 \
  schedule_web outbox_relay media_sanitizer notice_export_worker schedule_generation_worker excel_processor
sudo ./deploy/bin/compose.sh up -d --no-deps --wait --wait-timeout 180 nginx
sudo ./deploy/bin/compose.sh exec -T schedule_web curl -fsS http://127.0.0.1:3000/readyz
sudo ./deploy/bin/compose.sh ps -a
curl -fsS -o /dev/null -w 'HTTP %{http_code}\n' http://localhost/
```

If enabled, start the operations console separately with `sudo ./deploy/bin/compose.sh --profile operations up -d --no-deps --wait ops_console`. Verify administrator sign-in, role and scope restrictions, publication, scheduling and transfers, Excel upload, and public schedules. Review API, web and worker logs without exposing credentials.

If migration or verification fails, keep ingress and writers stopped. Image-only rollback after these schema and audit changes is unvalidated: follow the rehearsed database and MinIO restore plan together with the previous compatible application configuration. Do not remove volumes or reset data.

## 3. PostgreSQL and MinIO backup and isolated restore

These commands run on the server whose data is to be protected, from its active infrastructure directory. They require Docker access, GNU coreutils, Python 3 and enough protected disk space for a database dump, a MinIO volume archive, and the restored copies. They are a maintenance-window procedure for a single-node filesystem-backed MinIO volume. A distributed MinIO deployment, external database, external secret files, KMS or SSE-C requires the operator's topology-specific recovery procedure. Do not assume a local workstation backup contains server data.

The backup contains confidential records, object names, credential material and PostgreSQL role password hashes. Restrict the directory to the operator, encrypt a copy off-host, record its retention and separately protect the keys. Inspect the site's secret-file and KMS configuration and secure every required key before relying on the backup. The inventory checks readable objects and object versions; verify bucket policies, IAM, versioning and any encryption configuration required by your site as part of the isolated drill.

### Take a coordinated backup

Plan a maintenance window. Stop the checkout-specific recovery timer so it cannot restart writers, and stop all external clients, jobs and other applications that can write to PostgreSQL or MinIO. List timers with `systemctl list-timers --all 'milk-recovery-*'`; stop the timer for this checkout using its exact name and document how to restart it. From the active checkout, stop ingress and writers, then keep them stopped until **both** snapshots are complete:

```bash
sudo ./deploy/bin/compose.sh stop nginx schedule_web api_geteway ops_console \
  outbox_relay media_sanitizer notice_export_worker schedule_generation_worker excel_processor
sudo ./deploy/bin/compose.sh ps -a
```

Confirm no other writers or replicas remain; do not stop PostgreSQL. In the same shell, create a private backup directory and identify the existing database and MinIO volume. These commands record identifiers, not passwords:

```bash
umask 077
sudo install -d -m 0700 -o "$(id -u)" -g "$(id -g)" /var/backups/milk-schedule
milk_backup_dir="/var/backups/milk-schedule/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -m 0700 "$milk_backup_dir"
milk_pg_id=$(sudo ./deploy/bin/compose.sh ps -q db)
milk_minio_id=$(sudo ./deploy/bin/compose.sh ps -q minio)
test -n "$milk_pg_id" && test -n "$milk_minio_id"
milk_db_name=$(sudo docker exec "$milk_pg_id" printenv POSTGRES_DB)
milk_db_user=$(sudo docker exec "$milk_pg_id" printenv POSTGRES_USER)
printf '%s\n' "$milk_db_name" > "$milk_backup_dir/database-name.txt"
printf '%s\n' "$milk_db_user" > "$milk_backup_dir/database-owner.txt"
milk_minio_volume=$(sudo docker inspect "$milk_minio_id" --format '{{range .Mounts}}{{if and (eq .Destination "/data") (eq .Type "volume")}}{{.Name}}{{end}}{{end}}')
test -n "$milk_minio_volume"
sudo docker volume inspect "$milk_minio_volume" >/dev/null
```

The following dumps the application database and cluster-wide PostgreSQL roles. Check both commands succeed. `globals.sql` can contain password hashes and must stay private:

```bash
sudo docker exec "$milk_pg_id" sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$milk_backup_dir/postgres.dump"
sudo docker exec "$milk_pg_id" sh -c 'exec pg_dumpall -U "$POSTGRES_USER" --globals-only' > "$milk_backup_dir/globals.sql"
test -s "$milk_backup_dir/postgres.dump" && test -s "$milk_backup_dir/globals.sql"
```

Capture only the root credentials required for the isolated MinIO instance. This example requires credentials supplied as container environment variables. If the production server uses secret files, an external KMS or customer-supplied keys, use its own secure key backup and restore procedure; the example must not be treated as complete for that configuration:

```bash
sudo docker inspect "$milk_minio_id" | python3 -c 'import json,sys; e=dict(x.split("=",1) for x in json.load(sys.stdin)[0]["Config"]["Env"] if "=" in x); keys=("MINIO_ROOT_USER","MINIO_ROOT_PASSWORD"); assert all(e.get(k) and "\n" not in e[k] and "\r" not in e[k] for k in keys), "Use the site secret-file recovery procedure"; print("\n".join(k+"="+e[k] for k in keys))' > "$milk_backup_dir/minio-restore.env"
chmod 0600 "$milk_backup_dir/minio-restore.env"
```

With writers still stopped and MinIO running, record all buckets, versions, delete markers and SHA-256 hashes of readable object contents. This uses the published Excel processor solely as a Python MinIO client, shares the existing MinIO network namespace and does not publish a port:

```bash
sudo docker run --rm --network "container:$milk_minio_id" \
  --env-file "$milk_backup_dir/minio-restore.env" \
  -v "$PWD/deploy/bin/minio-backup-inventory.py:/inventory.py:ro" \
  --entrypoint python xjensu/excel-processor:2026-11-03-planner-groups-compact-1 \
  /inventory.py > "$milk_backup_dir/minio-inventory.json"
```

Make the MinIO volume snapshot while MinIO is stopped. The subshell restarts MinIO even if archiving fails; an incomplete or failed command must not be treated as a backup. The source volume is mounted read-only:

```bash
(
  set -e
  sudo ./deploy/bin/compose.sh stop minio
  trap 'sudo ./deploy/bin/compose.sh start minio >/dev/null' EXIT
  sudo docker run --rm --network none \
    --mount "type=volume,src=$milk_minio_volume,dst=/data,readonly" \
    --entrypoint tar pgrouting/pgrouting:15-3.5-develop -C /data -czf - . > "$milk_backup_dir/minio-data.tar.gz"
  test -s "$milk_backup_dir/minio-data.tar.gz"
)
(cd "$milk_backup_dir" && sha256sum postgres.dump globals.sql database-name.txt database-owner.txt minio-data.tar.gz minio-restore.env minio-inventory.json > SHA256SUMS)
(cd "$milk_backup_dir" && sha256sum -c SHA256SUMS)
```

Check MinIO is healthy. Keep application writers stopped until the isolated drill has passed and the operator decides whether to complete the upgrade or resume the old release. Retain the same backup directory for the matching database and MinIO snapshots.

### Restore into isolated scratch containers

First check the artifact hashes with `sha256sum -c SHA256SUMS` in the backup directory. Do not target the running `postgres`, `hanami_minio`, their networks or their volumes. These scratch names must be unused; choose unique names if they already exist. Both containers have `--network none` and publish no ports.

Create a scratch PostgreSQL container using the same PostgreSQL image as the source, restore cluster roles and then the database with its original owner. This example's scratch password is for the isolated temporary container only:

```bash
sudo docker run -d --name milk-restore-drill-pg --network none \
  -e POSTGRES_USER=milk_restore_operator -e POSTGRES_PASSWORD=temporary-isolated-password \
  -e POSTGRES_DB=postgres -v "$milk_backup_dir:/backup:ro" pgrouting/pgrouting:15-3.5-develop
sudo docker exec milk-restore-drill-pg sh -c 'until pg_isready -U milk_restore_operator -d postgres >/dev/null 2>&1; do sleep 1; done'
sudo docker exec milk-restore-drill-pg psql -X -v ON_ERROR_STOP=1 -U milk_restore_operator -d postgres -f /backup/globals.sql
sudo docker exec milk-restore-drill-pg createdb -U milk_restore_operator -T template0 -O "$milk_db_user" "$milk_db_name"
sudo docker exec milk-restore-drill-pg pg_restore --exit-on-error -U milk_restore_operator -d "$milk_db_name" /backup/postgres.dump
sudo docker exec milk-restore-drill-pg psql -X -U milk_restore_operator -d "$milk_db_name" -c 'SELECT max(filename) FROM schema_migrations;'
```

Confirm the migration version, application table counts, critical records, roles, grants, extensions and audit triggers against the source, and exercise a representative application read on an isolated network. A successful `pg_restore` alone does not establish that credentials, privileges or every application workflow work. The `milk_restore_operator` role is an isolated drill role, never a production account.

Restore the cold MinIO volume archive into a new scratch volume. Compare the archived files **before starting MinIO**, then start the scratch MinIO with the backed-up root credentials and any required separately recovered KMS keys. The example uses the exact MinIO image pinned in this release:

```bash
sudo docker volume create milk-restore-drill-minio
sudo docker run --rm --network none --mount type=volume,src=milk-restore-drill-minio,dst=/restore \
  -v "$milk_backup_dir:/backup:ro" --entrypoint tar pgrouting/pgrouting:15-3.5-develop \
  -xzf /backup/minio-data.tar.gz -C /restore
sudo docker run --rm --network none --mount type=volume,src=milk-restore-drill-minio,dst=/restore,readonly \
  -v "$milk_backup_dir:/backup:ro" --entrypoint tar pgrouting/pgrouting:15-3.5-develop \
  -dzf /backup/minio-data.tar.gz -C /restore
sudo docker run -d --name milk-restore-drill-minio --network none \
  --env-file "$milk_backup_dir/minio-restore.env" \
  --mount type=volume,src=milk-restore-drill-minio,dst=/data \
  pgsty/silo@sha256:a72e17773bdeb151999f9bf9d3bd842fb03850a577b730ab8c63343bb1f468fd \
  server /data --console-address :9001
sudo docker run --rm --network container:milk-restore-drill-minio \
  --env-file "$milk_backup_dir/minio-restore.env" \
  -v "$PWD/deploy/bin/minio-backup-inventory.py:/inventory.py:ro" \
  --entrypoint python xjensu/excel-processor:2026-11-03-planner-groups-compact-1 \
  /inventory.py > "$milk_backup_dir/minio-restored-inventory.json"
cmp "$milk_backup_dir/minio-inventory.json" "$milk_backup_dir/minio-restored-inventory.json"
```

If the restored MinIO is still starting, retry the inventory after confirming the scratch container is running. The inventory comparison includes bucket names, versioning, object-version identifiers, delete markers, sizes and content hashes. Verify the site's bucket configuration, permissions, external keys and actual application access separately. It does not prove a multi-node or KMS recovery.

Record the backup location, checksums, restore date, target image versions, checks performed and operator. After successful verification, remove only these scratch resources:

```bash
sudo docker rm -fv milk-restore-drill-pg
sudo docker rm -f milk-restore-drill-minio
sudo docker volume rm milk-restore-drill-minio
```

The `-v` flag above removes the anonymous volume of the explicitly named scratch database container. Never apply it to a production container or remove production volumes. Re-enable the documented recovery timer after either completing the cutover or restoring the previous service state.

## Operational notes

- Keep `.env.local`, generated network configuration and credentials private. Plain Compose configuration may expand secrets.
- Use `sudo docker system df` and `sudo docker buildx du` to inspect disk use. `sudo docker builder prune --all --force` clears build cache only; it can slow future builds. Never add `--volumes` to prune commands for routine cleanup.
- `docker compose down` stops/removes project containers and networks; adding `-v` also removes data volumes and is destructive.
- Check `sudo ./deploy/bin/compose.sh logs --tail=100 <service>` and health/readiness before changing firewall, database or antivirus settings.
# File-backed Compose secrets (recommended for new or maintenance deployments)

The default Compose setup supports legacy environment-file values for compatibility. A file-backed mode is available in `docker-compose.file-secrets.yml`. It keeps secret values out of container `Config.Env`; application processes read mounted files at startup. The migration is opt-in and does not start or restart containers.

On a Linux host using rootful Docker, first verify that numeric group ID `60000` is unused, then create the dedicated group:

```bash
getent group 60000
sudo groupadd --system --gid 60000 milk-secrets
```

If `getent` already reports a group, do not reuse that group. Choose an unused numeric GID and update `SECRET_GID` in `deploy/bin/migrate-env-secrets.py`, `FILE_SECRET_GID` in `deploy/bin/check-private-config.py`, and the `group_add` values in `docker-compose.file-secrets.yml` to the same value.

After the current `.env.local` and `deploy/ops/.env.local` pass the private-file permission check, run the one-time migration:

```bash
sudo ./deploy/bin/check-private-config.py
sudo ./deploy/bin/migrate-env-secrets.py
sudo ./deploy/bin/check-private-config.py
sudo ./deploy/bin/compose.sh --profile operations config --quiet
```

The migration creates root-owned `0440` secret files under `deploy/generated/secrets` with numeric group `60000`, records private rollback copies of the prior env files under a root-only directory, removes migrated secret assignments from `.env`, `.env.local`, the ops env file, and the existing Compose env file, and enables the overlay with non-secret path placeholders in `deploy/generated/compose.env`. Rollback file names are derived from repository-relative paths; the current configured backup paths are verified unique. That marker remains owned by the invoking deployment user with mode `0600`. The generated parent directory is changed to root-owned mode `0755` so the checkout owner cannot replace the protected secret directory. The secret directory is root:`milk-secrets`, mode `0711`: host users can resolve known secret paths for Compose metadata checks, but cannot list the directory or read values; only the dedicated container group can read the `0440` secret files. The private-config checker requires these owners and modes and verifies the required file names. The migration prints secret names/count only, never values. Before accepting migration, it now validates the resolved operations Compose model: the exact secret-file manifest, per-service least-privilege mounts, every `*_FILE` mapping, and Redis command/healthcheck consumers must match. It refuses to overwrite an existing secret directory. Keep the rollback copy root-only until the next deployment is healthy; then securely remove it according to your retention policy.

Review `docker-compose config --quiet` before a planned deployment. `deploy/bin/compose.sh` includes the overlay only when the marker is present. Schedule a maintenance window and deploy/recreate the Compose services so they receive the mounted files. Existing running containers retain their current environment until they are recreated. Validate `/readyz`, the API, Rails, Excel worker, PostgreSQL, Redis, and MinIO after rollout. Rollback by restoring the protected env-file copies, removing the marker, and redeploying the previous immutable image set.

Both deployment scripts require the marker and complete root-owned secret tree by default, stopping before pulling images or changing services if they are missing. All automated production workflows also pass `MILK_REQUIRE_FILE_SECRETS=1` explicitly. After migration, verify that `python3 deploy/bin/check-private-config.py --require-file-secrets` succeeds. Direct Compose commands remain available for local development; if a developer intentionally invokes the deploy scripts against an isolated local environment, `MILK_REQUIRE_FILE_SECRETS=0` opts out explicitly. Never set that override on a shared or production host.

The file-backed mode protects values from Docker's stored container environment and Redis process arguments. It does not protect a secret from host root, Docker administrators, or an application process that needs to use it. Restrict host/Docker access, retain `0600` env-file permissions, back up secret files securely, and rotate credentials through a separate coordinated procedure.
