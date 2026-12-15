# University GitHub Actions and server deployment guide

This guide covers the four repositories that make up the service: infrastructure, API, Rails web, and Excel processor. It describes how to move them to a university GitHub organization, configure static analysis, publish immutable Docker images, and deploy a push from the selected branch to the server.

For the expanded 2026-12-15 handoff, including a detailed clean-repository import procedure, exact SonarQube setup, required GitHub secrets/variables, separate SSH trust paths, server preparation, and automatic deployment checklist, see [the dedicated CI/CD server setup guide](security/GITHUB_ACTIONS_CI_CD_SERVER_SETUP_2026-12-15.md).

## 1. Repositories and existing workflows

Keep the four source repositories separate. Each application workflow deploys only its own service; the infrastructure workflow publishes shared infrastructure images and the scheduler.

| Repository | Workflow | Checks and security scans | Image and deploy target |
|---|---|---|---|
| `milk_schedule_infrastructure` | `.github/workflows/security.yml` | Python compile, Bandit, Semgrep, Gitleaks, Trivy config, shell syntax, optional SonarQube, Docker Scout | scheduler, Redis, PostgreSQL, ClamAV signatures, MinIO initializer, edge; then infrastructure rollout |
| `milk_schedule_api` | `.github/workflows/security-and-deploy.yml` | Ruby syntax, Bundler Audit, Semgrep, Gitleaks, RSpec, optional SonarQube, Docker Scout | `table-api`; then API rollout |
| `milk_schedule_frontend` (Rails) | `.github/workflows/ci.yml` | Brakeman, Importmap audit, RuboCop, Rails tests, Semgrep, Gitleaks, optional SonarQube, Docker Scout | `table-bsut-by`; then Rails rollout |
| `milk_schedule_excel_processor` | `.github/workflows/security-and-deploy.yml` | Python compile, Bandit, `pip-audit`, Semgrep, pytest, Gitleaks, optional SonarQube, Docker Scout | `excel-processor`; then worker rollout |

The current workflows are pinned to immutable GitHub Action commit SHAs. Dependabot updates GitHub Actions, Dockerfiles, and the configured package ecosystems weekly. Security scans that fail block image publication and deployment.

## 2. Create clean university repositories

Create four empty repositories under the university organization. Confirm the university's required visibility and licensing before making source code public. Do not initialize the repositories with README/license files; the first push will provide the initial content.

Do not copy the whole multi-repository workspace with `cp -a` or `git add -A`: the workspace contains nested Git checkouts, local environment files, backups, generated release archives, and research data. Prepare a separate staging copy from each source Git repository and transfer only tracked content.

For each source repository, use its own clone and review the staged file list before pushing. Example for infrastructure:

```bash
git clone --no-local --branch codex/react-admin-redesign \
  git@github.com:Xjensu/milk_schedule_infrastructure.git university-infrastructure
cd university-infrastructure
git status --short
git ls-files
```

Replace the branch with the agreed release branch for each source repository. In the staging copy, remove only files that the university has decided not to receive. Preserve application source, Docker/Compose files, migration files, lockfiles, workflows, required deployment scripts, `README.md`, `.gitignore`, and the security/deployment reports that form part of the handoff. Exclude `.env*` working files, private keys, database or object-store data, backups, `dist/` archives, local caches, and generated temporary files. Never copy `.git` from one repository into another.

After review, create the clean initial history and push it to the university repository:

```bash
git switch --orphan main
git add -A
git status --short
git diff --cached --name-only
git diff --cached --check
```

Review every staged filename and inspect the staged changes for credentials or data exports. Only then commit and push:

```bash
git commit -m "Initial university project import"
git remote add university git@github.com:UNIVERSITY/milk_schedule_infrastructure.git
git push -u university main
```

Repeat using the correct source branch and university URL for API, Rails, and Excel. If preserving source history is required, use a reviewed history-migration plan instead of the orphan-branch procedure.

### Update the workflow for the new owner

Before enabling deployment in a university repository, update its workflow and deployment configuration:

1. Change image namespaces from `xjensu` to the university Docker Hub namespace in all image tags, Scout scan names, and `docker push` commands.
2. Replace `codex/...` branch entries in `on.push.branches` and the production job's `github.ref` conditions with the chosen production branch. A clean handoff should normally deploy only `main`.
3. Confirm the infrastructure checkout's Git remote on the server points to the university infrastructure repository and its deployment branch.
4. Confirm each source workflow invokes the expected script from the infrastructure checkout: `deploy/bin/deploy-image.sh` for API, Rails, and Excel; `deploy/bin/deploy.sh` for infrastructure.
5. Update the image namespace/defaults in deployment configuration and release verification scripts. Do not assume changing the workflow tag alone updates every Compose default.
6. Search the four repositories for `Xjensu`, `xjensu`, the old branch names, and personal server paths. Resolve every remaining reference intentionally.

Run CI with `AUTO_DEPLOY=false` before changing server remotes or allowing any production deployment.

## 3. Set up GitHub Actions in every repository

Repeat these steps separately in all four repositories. GitHub repository secrets and variables are not shared automatically between repositories.

### 3.1 Enable security reporting

In each repository, open **Settings → Security → Code security and analysis**. Enable code scanning if the university GitHub plan supports it. The workflows upload SARIF only when the repository variable `CODE_SCANNING_ENABLED` is set to `true`.

Set repository variable:

| Name | Value |
|---|---|
| `CODE_SCANNING_ENABLED` | `true` after code scanning is enabled; otherwise leave unset so upload steps are skipped |
| `AUTO_DEPLOY` | `false` during setup and initial CI review |
| `SONAR_HOST_URL` | Your SonarQube Server or SonarQube Cloud URL; leave unset to skip Sonar analysis |

Create separate SonarQube projects from each repository's `sonar-project.properties`. Add `SONAR_TOKEN` as a secret in the same scope that the workflow uses. The Sonar job waits for the Quality Gate. A configured URL without a valid token/project will fail the check.

### 3.2 Create the `production` Environment

Open **Settings → Environments → New environment**, create `production`, and restrict its allowed deployment branches to the selected production branch (normally `main`). The jobs that publish or deploy images already declare `environment: production`.

For automatic deployment on every push to the production branch, do not configure required reviewers on this environment. Add reviewers if you want a manual gate; in that case a push will wait for approval rather than deploying immediately.

Add these **Environment secrets** in each repository:

| Secret | Value |
|---|---|
| `DOCKERHUB_USERNAME` | A dedicated Docker Hub robot/service account username, or an organization account intended for CI |
| `DOCKERHUB_TOKEN` | A revocable Docker Hub access token with permission to push the images used by that repository |
| `DEPLOY_HOST` | The server DNS name or address reachable from the GitHub runner |
| `DEPLOY_USER` | A dedicated, non-root Linux deployment account |
| `DEPLOY_PORT` | SSH port, usually `22` |
| `DEPLOY_PATH` | Absolute path to the dedicated deployment checkout, for example `/srv/milk_schedule` |
| `DEPLOY_SSH_PRIVATE_KEY` | Private half of a dedicated runner-to-server SSH key; store only in GitHub Secrets |
| `DEPLOY_KNOWN_HOSTS` | Verified server host-key line(s), obtained and checked through a trusted channel |
| `SONAR_TOKEN` | Optional Sonar token when `SONAR_HOST_URL` is configured |

If Docker Hub repositories are private, grant the token only the repository access needed for these images. Prefer an organization access token for organization-owned automation or a dedicated robot account; do not use a personal account password. Set a rotation/expiry reminder and revoke old tokens after rotation.

The workflow uses a strict SSH host-key check. Do not replace `DEPLOY_KNOWN_HOSTS` with an unchecked `ssh-keyscan` result or disable `StrictHostKeyChecking`.

### 3.3 Configure repository rules

Create a ruleset for the production branch:

- Require pull requests and the successful CI/security checks before merging.
- Require review of workflow and deployment changes.
- Block force-push and branch deletion.
- Restrict direct pushes to administrators/release maintainers as appropriate.
- Keep production environment branches restricted to the deployment branch.

For private repositories, confirm that the university's GitHub plan supports the required Environment secrets and protection rules. If not, use repository Actions secrets for the deployment job and compensate with strict branch protection and minimal repository access; do not put any secret in a variable or workflow file.

## 4. Prepare the server

The deployment jobs run on GitHub-hosted runners and connect outbound to the server over SSH. Set up the server before setting `AUTO_DEPLOY=true`.

### 4.1 Dedicated deployment account and checkout

Install a supported Docker Engine and Docker Compose plugin. Create a dedicated deployment account and checkout directory, then deploy the infrastructure repository using the project's deployment guide. Keep `.env.local`, `deploy/generated/`, database data, object-store data, and backups outside Git tracking.

The workflow changes the server checkout to the commit fetched from the configured deployment branch (`git reset --hard FETCH_HEAD`). Use a dedicated checkout with no hand-edited tracked files. Keep server-only configuration in ignored/private paths and verify it is backed up separately.

The deployment account must be able to run the project's Compose commands non-interactively. Membership in the `docker` group grants effectively root-equivalent access on the host; account for that in access control and do not reuse a general-purpose user.

### 4.2 Two separate SSH trust directions

There are two independent keys:

1. **GitHub runner → server:** generate a dedicated key pair. Store the private key as `DEPLOY_SSH_PRIVATE_KEY`; add its public key to the deployment account's `authorized_keys`. The Actions job uses `DEPLOY_KNOWN_HOSTS` to verify the server.
2. **Server → GitHub:** the server runs `git fetch infrastructure <branch>`. Give the deployment account a separate read-only GitHub deploy key and configure the server's `infrastructure` remote to use it. Do not reuse the runner-to-server key.

Example key generation on a trusted administration machine:

```bash
ssh-keygen -t ed25519 -a 64 -f ./github-actions-to-server -C github-actions-deploy
ssh-keygen -t ed25519 -a 64 -f ./server-to-github-readonly -C server-readonly-github
```

Store the first private key in GitHub Secrets and install only its `.pub` file on the server account. Add the second public key as a read-only deploy key to the university infrastructure repository; install its private key only for the server deployment account with mode `0600`. Verify and record the server's SSH host key fingerprint independently before entering the corresponding host-key line in `DEPLOY_KNOWN_HOSTS`.

If a GitHub-hosted runner cannot reach the server without opening SSH broadly, use a controlled VPN/tunnel or a properly isolated self-hosted runner. A self-hosted runner executing repository workflows has access to the machine it runs on; isolate it from application data and never run untrusted pull-request code on a privileged production runner.

### 4.3 Configure Docker Hub pull access and private application settings

If published images are private, configure Docker login for the deployment account using a read-only/pull-only credential where Docker Hub permissions allow it. Populate `.env.local` and `deploy/generated/compose.env` by following `deploy/DEPLOYMENT_GUIDE.md`; validate permissions and Compose configuration before enabling automation:

```bash
cd /srv/milk_schedule
./deploy/bin/check-private-config.py
./deploy/bin/compose.sh config --quiet
./deploy/bin/compose.sh ps
```

Keep PostgreSQL and MinIO backups outside the Docker volumes and rehearse restoration on an isolated environment before the first production update. The API workflow creates a PostgreSQL backup before migration deployment; it does not replace the regular PostgreSQL and MinIO backup process.

## 5. Prove CI, then enable push-to-deploy

1. Push the clean repository snapshot with `AUTO_DEPLOY=false`.
2. Open **Actions** in each repository. Confirm the expected workflow ran on the intended commit. Review Bandit/Semgrep/Brakeman/audit/Gitleaks/Trivy/Sonar results and any uploaded SARIF/artifacts. Fix findings or document a reviewed exception; do not disable a failing gate to force image publication.
3. Ensure the image namespace and all server remotes point to the university-owned repositories. Run the deployment manually once using the existing release guide and verify service readiness.
4. After the manual rollout and recovery plan are ready, set `AUTO_DEPLOY=true` in each repository's **Actions Variables**.
5. A subsequent push to the configured production branch runs the checks, builds and scans immutable `sha-<commit>` images, publishes them to Docker Hub, then connects to the server and rolls out that commit. Pull requests do not receive production deployment secrets and do not deploy.
6. For the next update, merge/push the change to that same production branch. The workflow is the release path; do not also manually rebuild a mutable `latest` tag.

Set `AUTO_DEPLOY=false` to stop new automatic releases. It does not roll back a deployment already in progress. Rollback uses a previously published immutable image and must account for database migration compatibility.

## 6. What blocks deployment

- **Brakeman, RuboCop, Rails tests, Importmap audit:** Rails workflow checks.
- **Semgrep, Bandit, Bundler Audit, `pip-audit`, Gitleaks:** source/dependency/secret scans.
- **Trivy configuration scan:** infrastructure Dockerfile/Compose policy gate.
- **Docker Scout:** critical/high image CVE gate before image push.
- **SonarQube:** optional until `SONAR_HOST_URL` and `SONAR_TOKEN` are configured; once configured, the workflow waits for Quality Gate.
- **SSH or server readiness failures:** publishing can succeed while rollout fails; inspect the GitHub job log and server service health. The workflow must not be treated as a backup or recovery mechanism.

Some existing images may fail the high-severity gates because prior scans found unresolved findings. A failed gate means that commit was not published/deployed through this workflow. Review the matching security report and scan artifact before deciding how to proceed.

## 7. Operational checklist

For each repository, confirm:

- `main` is the default branch and production branch filter in the workflow matches it.
- The production Environment permits only that branch.
- Required branch protection checks match actual job names.
- `AUTO_DEPLOY=false` during setup; set `true` only after manual rollout succeeds.
- Docker Hub image namespace and permissions are correct.
- Sonar project key and token match the repository if Sonar is enabled.
- Runner-to-server and server-to-GitHub SSH keys are separate and correctly scoped.
- `DEPLOY_PATH` is the dedicated infrastructure checkout; server-only files are ignored and backed up.
- A database/object-store restore rehearsal has been completed before first production deployment.
- GitHub Actions run for the exact commit and the deployment job completes successfully.

## References

- [GitHub Actions deployment environments](https://docs.github.com/en/actions/concepts/workflows-and-actions/deployment-environments)
- [Manage GitHub deployment environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)
- [Trigger workflows with branch filters](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)
- [Docker Hub access tokens](https://docs.docker.com/security/access-tokens/)
- [SonarQube Server GitHub Actions integration](https://docs.sonarsource.com/sonarqube-server/analyzing-source-code/languages/github-actions)
