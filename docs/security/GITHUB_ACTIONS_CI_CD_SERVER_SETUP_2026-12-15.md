# GitHub Actions CI/CD and server deployment setup

This guide describes how to transfer the project to new university-owned GitHub repositories, configure security checks, and deploy successful commits automatically to a Linux server. The workspace contains four independent Git repositories. Keep them separate unless the university explicitly approves a monorepo migration.

**Current account limitation:** GitHub Actions are unavailable on the current personal account. No account settings, secrets, runs, or workflow access should be attempted there. The workflow files are prepared in the repositories; activate and configure them only after the university or replacement GitHub account/repositories are ready. Until then, use the documented local checks and manual deployment procedure.

## 1. Repositories and release behavior

| Repository | Current source directory | Image | Existing checks |
|---|---|---|---|
| Infrastructure | repository root | scheduler, Redis, PostgreSQL, ClamAV signatures, MinIO initializer, edge | Python compile, Bandit, Semgrep, Gitleaks, Trivy config, shell syntax, SonarQube when configured, Docker Scout |
| API | `apps/api_geteway` | `table-api` | Ruby syntax, Bundler Audit, Semgrep, Gitleaks, RSpec, SonarQube when configured, Docker Scout |
| Rails web | `apps/schedule_web` | `table-bsut-by` | Brakeman, Importmap audit, RuboCop, Rails tests, Semgrep, Gitleaks, SonarQube when configured, Docker Scout |
| Excel processor | `apps/excel_processor` | `excel-processor` | Python compile, Bandit, pip-audit, Semgrep, pytest, Gitleaks, SonarQube when configured, Docker Scout |

The workflows already exist in each repository and pin GitHub Actions by commit SHA. Infrastructure now runs its security/configuration CI on every pushed branch; only `main` and `codex/react-admin-redesign` are eligible for its publish/deploy jobs. The application repositories run CI on pull requests and their listed branches. A push to an eligible deployment branch first runs that repository's required checks. Only if they pass and the repository variable `AUTO_DEPLOY` is `true` does the workflow build an immutable `sha-<commit>` image, scan it, publish it to Docker Hub, and use SSH to update the server. Pull requests and non-release branches do not have a production deployment job.

Configured branch filters today:

| Repository | Current deployment branches |
|---|---|
| Infrastructure | `main`, `codex/react-admin-redesign` |
| API | `main`, `codex/day-planner-20261103` |
| Rails web | `main`, `codex/admin-react-redesign-v2-2026-12-02` |
| Excel processor | `main`, `codex/simple-deployment-2026-10-17` |

After handoff, change these filters and deployment conditions to the university's chosen protected release branch, normally `main`. A commit is deployed after its checks pass; “immediately” does not bypass a failing SAST, dependency, image, or quality-gate check.

## 2. Create clean university repositories

1. Confirm the university organization, repository visibility, license, Docker Hub owner, and whether source history must be preserved. Do not publish until university data and source redistribution rights are confirmed.
2. Create four empty GitHub repositories without generating a README or license. Suggested names: `milk_schedule_infrastructure`, `milk_schedule_api`, `milk_schedule_frontend`, `milk_schedule_excel_processor`.
3. Work from a separate clone of each source repository. Do not copy the whole workspace: the root contains nested repositories, ignored local datasets, backups, generated outputs, and environment files.
4. Review the tracked file list and the clean-import staging tree. Keep source code, migrations, Docker/Compose files, lockfiles, workflows, deployment scripts required by that repo, README files, `.gitignore`, scanner configuration, and the final security/deployment reports. Exclude `.env` files, credentials, database/object-store data, backups, caches, local build output, private university data, and disposable AI-agent notes. Preserve license/copyright notices and university materials that must be delivered.
5. Use a new staging clone; never remove `.git` from the only working copy. Example for the infrastructure repository:

```bash
git clone --no-local --branch codex/react-admin-redesign \
  git@github.com:Xjensu/milk_schedule_infrastructure.git university-infrastructure
cd university-infrastructure
git status --short
git ls-files
```

Use the corresponding source URL and agreed source branch for each application repository. If the source repository contains pending local commits, push/review them before importing. The clean-history option below intentionally imports a snapshot with a new history; use an approved history-preserving migration if the university needs the original commits.

For a new university remote, create an isolated staging copy, then:

```bash
git switch --orphan main
git add -A
git status --short
git diff --cached --name-only
git diff --cached --check
# Review every staged path and inspect secret-scanner output before proceeding.
git commit -m "Initial university project import"
git remote add university git@github.com:UNIVERSITY/milk_schedule_infrastructure.git
git push -u university main
```

Repeat for API, Rails web, and Excel, changing the remote path. Do not use this procedure in a working checkout that contains local changes or user data. Before each initial push, run a secret scan and inspect staged names/content; `.gitignore` does not remove secrets that are already tracked.

### Update ownership-specific configuration before deployment

In all four repositories and on the server:

- Replace `xjensu`/`Xjensu` image namespace and GitHub URLs with the university-owned Docker Hub/GitHub namespace.
- Change `on.push.branches` and deploy-job ref conditions to the selected branch.
- Review each `sonar-project.properties` and give the university's SonarQube instance unique project keys.
- Update server-side `infrastructure` Git remote to the university infrastructure repo.
- Check deployment image names/defaults and release verification, not only the workflow's image tag.
- Search for old owner names, personal paths, domains, and branch names. Keep only references that are required for source attribution or documented history.
- Update GitHub rulesets, organization Actions allow-list, and Docker Hub access for the new owner.

Do not enable deployment until one non-deploying CI run has passed for each repository and the deployment owner has reviewed the clean file lists.

## 3. Configure repository Actions settings

Repeat these settings in every repository; secrets and variables do not automatically carry across repositories.

### Repository variables

Open **Settings → Secrets and variables → Actions → Variables**:

| Variable | Value |
|---|---|
| `AUTO_DEPLOY` | `false` during setup; change to `true` only after server preparation and a successful manual rollout |
| `CODE_SCANNING_ENABLED` | `true` if the GitHub plan and repository allow SARIF upload; otherwise leave unset |
| `SONAR_HOST_URL` | HTTPS URL of the accessible SonarQube server; leave unset to skip Sonar analysis |

The project keys are defined in `sonar-project.properties` in each repo. Change them to unique university-owned names before connecting the new instance.

### SonarQube setup

1. Provision SonarQube Server with a supported version, persistent database/storage, HTTPS, backups, and access controls. A private SonarQube host must be reachable from GitHub-hosted runners; do not expose an unauthenticated server to the Internet. An outbound-connected self-hosted runner is an alternative, but isolate it from production data and never run untrusted pull-request code on a privileged runner.
2. Create one SonarQube project per repository and align its project key with that repo's `sonar-project.properties`.
3. Create a project-scoped analysis token. Add it as the Actions secret `SONAR_TOKEN` in that repository (or as an environment secret if the workflow is changed to read it from `production`). Do not commit tokens or put them in Actions variables.
4. Set `SONAR_HOST_URL` to the exact base URL. Run a pull request or `workflow_dispatch`, then confirm the Sonar job and Quality Gate finish successfully. The workflow waits for the gate. An unset URL skips the job; a configured URL with an absent/invalid token or project fails CI.
5. Protect the quality profile and gate; review new findings instead of lowering the gate to make a build pass.

### Create the production Environment and secrets

Open **Settings → Environments → New environment**, create `production`, and restrict deployment branches to the chosen release branch. Add required reviewers if a human approval before release is desired. To deploy automatically as soon as checks pass, do not set required reviewers on this environment.

Add these Environment secrets to each repository that publishes/deploys an image:

| Secret | Purpose |
|---|---|
| `DOCKERHUB_USERNAME` | Dedicated Docker Hub robot/service account |
| `DOCKERHUB_TOKEN` | Revocable token allowed to push only the required image repositories |
| `DEPLOY_HOST` | Server hostname or IP reachable by the runner |
| `DEPLOY_USER` | Dedicated Linux deployment account |
| `DEPLOY_PORT` | SSH port, normally `22` |
| `DEPLOY_PATH` | Absolute path to the dedicated infrastructure checkout, e.g. `/srv/milk_schedule` |
| `DEPLOY_SSH_PRIVATE_KEY` | Private key for GitHub runner → server SSH |
| `DEPLOY_KNOWN_HOSTS` | Server host-key line independently verified through a trusted channel |
| `SONAR_TOKEN` | SonarQube project analysis token when Sonar is enabled |

If an image is private, configure a separate pull-only Docker Hub credential on the server. Do not reuse the CI push token there. Rotate tokens and keys, and revoke them when the project changes owners.

### Branch protection and Actions

Create a ruleset for the release branch:

- Require pull requests and the CI/security checks before merge.
- Require review for workflow, deployment, and secret-handling changes.
- Block force-push and branch deletion.
- Allow only intended maintainers to update the release branch.
- Ensure the production Environment permits only that release branch.

Use least-privilege workflow permissions. The current pipelines use `contents: read` plus `security-events: write` for SARIF. Review the Actions allow-list in the new organization because it may block pinned actions.

## 4. Prepare the Linux server

GitHub-hosted runners connect to the server over SSH. Set up the server and perform the initial deployment manually before enabling `AUTO_DEPLOY`.

### Deployment checkout and server-side Git access

Install a supported Docker Engine and Compose plugin. Create a dedicated deployment account and checkout under the configured `DEPLOY_PATH`; deploy infrastructure using `deploy/DEPLOYMENT_GUIDE.md`. Keep `.env.local`, generated compose environment, discovery credentials, PostgreSQL data, MinIO data, and backups out of Git.

The infrastructure workflow executes `git fetch infrastructure <branch>` and `git reset --hard FETCH_HEAD` in the server checkout. Keep tracked files there pristine and dedicate this checkout to CI deployment. The reset discards tracked local edits. Put server-only configuration in ignored/private locations and back it up separately.

Use two unrelated SSH keys:

1. **Runner → server:** generate a dedicated key pair. Put its private key in `DEPLOY_SSH_PRIVATE_KEY` and install its public key for the deployment account. Put the independently verified server host key in `DEPLOY_KNOWN_HOSTS`. The workflow uses strict host-key checking; do not replace it with an unchecked `ssh-keyscan` result.
2. **Server → GitHub:** generate a separate read-only deploy key for the university infrastructure repository. Install its private half only for the deployment account and set file mode `0600`. Add the public half as a read-only GitHub deploy key. The server needs this because it performs its own `git fetch`.

The deployment account must be able to run the project Compose commands non-interactively. Docker socket/group access is effectively root-level host access; restrict who can use this account. Do not run CI deployment through a root SSH account.

### Private settings, image pulls, backups

Follow `deploy/DEPLOYMENT_GUIDE.md` to prepare `.env.local`, `deploy/generated/compose.env`, secret files, firewall, systemd recovery/signature timers, and storage. Configure server-side Docker Hub pull access if images are private. Before enabling automatic releases:

```bash
cd /srv/milk_schedule
./deploy/bin/check-private-config.py
./deploy/bin/compose.sh config --quiet
./deploy/bin/compose.sh ps
```

Set up regular PostgreSQL and MinIO backups to storage outside this host and outside Docker volumes. Perform a restore rehearsal in an isolated environment. The API rollout may create a PostgreSQL dump before migration; this is not a substitute for off-host backups or MinIO restore testing.

## 5. Validate, then enable automatic deployment

1. Keep `AUTO_DEPLOY=false`. Push to a test branch or open a pull request. Confirm the expected checks run in all four repositories.
2. Review Brakeman, Bandit, Semgrep, dependency audit, Gitleaks, Sonar Quality Gate, Trivy config, and Docker Scout results. Download SARIF/artifacts. Fix findings or document a reviewed, scoped exception; do not disable a failing gate to force publication.
3. Build and scan images, verify Docker Hub names and server remotes, then do one approved manual deployment and check service readiness/logs.
4. Verify backup/restore readiness and rollback steps. API migrations may not be safely reversible; use backward-compatible migration sequencing and keep the previous immutable images available.
5. Set `AUTO_DEPLOY=true` in each intended repository and push to its protected production branch. A future commit is deployed automatically after all checks in that repository pass.
6. Watch **Actions** through completion and verify the deployed image SHA, service health endpoints, and logs. If a check fails, the image is not published and the deploy job is not run. Set `AUTO_DEPLOY=false` to stop future automatic releases; it does not cancel a deployment already in progress.

Each app workflow deploys only that app service. The infrastructure workflow publishes shared service images and deploys infrastructure/scheduler. For coordinated API + web + migration releases, sequence compatible changes deliberately and review the release handoff; separate repository pushes are separate release events.

## 6. Checks in the current security review

The static checks are configured in source workflows; GitHub-hosted results are available only after the commits are pushed and Actions has executed them. Per the user's instruction, this review did not access the existing GitHub account or query Actions; no hosted run status is claimed. When a new university account is available, follow the setup steps above and verify runs there. Docker Scout could not complete a local API candidate scan: after freeing abandoned Scout temporary directories, both full and Debian-only scans failed downloading the Java advisory database from GHCR with `PROTOCOL_ERROR`. Do not report either check as a pass until a completed Actions run or local report is available.

The local API candidate build is only a scan artifact; it was not pushed and did not replace any running container. Its Trivy 0.77.0 output is recorded in the security report. Current known image CVEs, unresolved findings, scan limitations, and the decision options are in `FINAL_SECURITY_REPORT_2026-12-15.md` and `CONTAINER_SECURITY_AUDIT_2026-12-15.md`.

Both infrastructure and app-image deployment scripts now run `compose-security-summary.py --check-runtime` after updates. Infrastructure deploys and API-image deploys also refresh `ops_console` only when it is already running. The post-deploy gate checks running services against Compose for read-only roots, dropped/added capabilities, `no-new-privileges`, the configured user, and unexpected sensitive environment keys. It prints key names only. A failed gate returns nonzero; it does not automatically roll back, so operators must inspect the health report and use the documented recovery procedure. The current local stack intentionally fails this check until its stale containers are recreated from the reviewed Compose revision.

For a hosted CI result, push the reviewed changes to a branch with the PR workflow enabled, open a pull request, and wait until all required checks have completed. If GitHub checks remain pending or fail, use the Actions run logs and uploaded SARIF/artifacts; do not enable auto-deploy until the required checks are green.

The existing personal GitHub account cannot run Actions. Do not try to enable or query Actions there. Create the university-owned account/organization and repositories first, transfer or push the reviewed clean repository contents there, then configure its Actions and secrets by following this guide. The workflows now include Trivy 0.77.0 High/Critical image gates in addition to Docker Scout; current local candidates have unresolved findings and are expected to block image publication. No hosted workflow run has been performed.

## 7. New-owner handoff checklist

- [ ] University ownership, repository visibility, license, Docker Hub namespace, and image permissions agreed.
- [ ] Four clean repositories created and staged file lists reviewed.
- [ ] Private environments, backups, exports, local databases, caches, and AI-agent scratch files excluded.
- [ ] Branch names, image namespaces, Sonar project keys, server remotes, and deployment defaults updated.
- [ ] Workflows, Dependabot, repository rulesets, Actions allow-list, Code Scanning, and SonarQube validated.
- [ ] Runner-to-server and server-to-GitHub keys are separate, minimal, revocable, and verified.
- [ ] Server checkout, Docker pull access, private settings, disk space, and health checks validated.
- [ ] Off-host PostgreSQL/MinIO backups and isolated restore rehearsal completed.
- [ ] CI passes with `AUTO_DEPLOY=false`; manual release and recovery steps reviewed.
- [ ] `AUTO_DEPLOY=true` enabled only for repositories and branches intended to deploy.


### Docker Scout VEX matching note

The Docker Scout gate must use a digest-scoped OpenVEX product PURL when the candidate image has an attested SBOM. A tag-based statement may be loaded but ignored. The Excel and infrastructure helpers now inspect the built image ID and bind each narrowly scoped Perl assessment to that digest. Do not replace this with a broad CVE ignore; keep the module-presence check and image digest in the statement. See the [Docker Scout VEX guide](https://docs.docker.com/learn/content/document-vulnerabilities-that-dont-affect-your-app/).

## Image findings baseline policy (2026-12-15)

The image workflows retain full Trivy JSON inventories and compare them to package-specific, expiring baselines. The gate fails for any new Critical/High `(CVE, package, ecosystem)` tuple, any severity increase, an expired or malformed baseline, or an invalid scan report. Each existing baseline entry records the scanned image digest, source commit, rationale, risk, remediation plan, and expiry (2027-01-15). Baselines are reviewed and reduced when vendor fixes become available; they are not VEX suppressions and do not mark vulnerabilities as false positives. Docker Scout output is reporting-only because its local advisory-database downloads were incomplete for some services; Trivy is the CI blocker for new image findings. Do not extend baseline expiry without review and a fresh scan.

The workflow YAML passed Ruby YAML parsing and `actionlint` v1.7.12 locally after these edits. Hosted Actions have not been run: the current personal account is unavailable, and the new university/replacement account is not yet configured.
