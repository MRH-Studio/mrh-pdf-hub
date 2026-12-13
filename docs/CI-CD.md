# GitHub Actions and VPS updates

The checkout contains five workflows. CI and Security run on pull requests into `main` and pushes to `main`. Security calls Docker validation once. A manual Docker run is also available. Release publication and production deployment are separate manual operations.

| Workflow | Required evidence |
| --- | --- |
| CI | Node 24 installs the npm lockfile, lints the existing browser modules, checks their types and packages the static frontend. Python 3.12 installs the pinned requirements, runs Ruff and executes the entire test suite. Pytest leases dedicated Atlas suite and restore namespaces. Redis runs as a job service. Chromium, LibreOffice, Tesseract, Java and the pinned veraPDF CLI run on Linux. Missing mandatory tests, skips and nonzero commands fail the check. |
| Security | Audits the installed Python dependency graph and npm lockfile. Gitleaks scans Git history with redacted output. The Security gate requires the dependency and container jobs to succeed. |
| Docker validation | Builds server and engine targets locally, checks both Compose profiles, exercises a temporary Linux stack, verifies a private download after service recreation, runs a database dump/restore and scans application and infrastructure images. High or critical image findings fail the job. |
| Deploy | Accepts a manual dispatch from main. Looks up successful CI and Security **push runs for the exact commit** before entering the production environment. One production rollout runs at a time. |
| Release | Validates the requested existing version tag, its ancestry and the tagged commit's CI and Security runs. Publishes generated notes and a downloadable changelog with links to those runs. |

## Owner setup on GitHub

1. Use an owner-controlled private repository. Connect this local checkout only when publication is authorized. Commit the reviewed sources and lockfile. GitHub needs the workflow files on its default branch for manual dispatch.
2. Select standard GitHub-hosted Ubuntu runners, default read-only token permissions and approval for outside contributors. Disable paid overages or configure a zero-spend stopping budget before enabling Actions. Set a short artifact retention policy. The artifact step uploads reports only in private repositories. Anyone with repository read access can download them during retention. GitHub does not provide a separate per-reader ACL for a normal workflow artifact. [Artifact access](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)
3. Protect main. Require a reviewed pull request, current CI checks, Security checks, and approval of changes to workflows, deployment code, Dockerfile and dependencies. Disable force pushes, deletion and bypasses. Run the checks once so their names appear in the required-check selector. Protect version tags matching `v*` against update/deletion and restrict creation to release owners.
4. Create environments named `production` and `release`. Restrict both to main, configure required owner review and prevent self-review where the plan supports it. Confirm the gates before enabling dispatch. Keep the deployment SSH key out of repository-level secrets. If the private repository plan lacks required reviewers, restrict manual release/deploy access to authorized owners and use a separate owner-controlled approval path before configuring production credentials. [Secure workflow configuration](https://docs.github.com/en/actions/reference/security/secure-use)
5. Enable Dependabot for the four ecosystems in `.github/dependabot.yml`. Review upgrades with both CI and Security. Actions use release commit SHAs. The CLI installers verify SHA-256 before extraction.

Private repositories draw from the account's included monthly runner usage. Storage accrues over time and plan allowances can change. Review the owner's Billing dashboard for actual remaining minutes and storage. Standard-hosted public runners have different terms. This project uses bounded job timeouts, no scheduled builds, one image-validation run per Security workflow and three-day reports. A successful local check consumes no GitHub Actions minutes. [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

## Production environment secrets

| Environment secret | Value |
| --- | --- |
| `VPS_HOST` | SSH hostname or IPv4 address |
| `VPS_PORT` | SSH TCP port |
| `VPS_USERNAME` | Dedicated deployment account for Project-2 |
| `VPS_SSH_PRIVATE_KEY` | Multiline dedicated, noninteractive deployment key |
| `VPS_SSH_KNOWN_HOSTS` | Owner-verified SSH host key entry, including the bracketed host and port for a nonstandard port. Verify its fingerprint out of band. |
| `VPS_PROJECT_PATH` | Canonical existing source directory, normally `/home/mrh123/apps/mrh-pdf-hub` |

The VPS keeps its existing `.env`, data encryption key, database passwords, Gmail App Password, Cloudflare and NVIDIA credentials. The runner sends committed application sources over strict-host-key SSH. It builds the release on the VPS. Treat membership in the Docker group as privileged host access. Restrict the key and account accordingly.

## First installation and update

Use the [deployment guide](DEPLOYMENT.md) to initialize an empty installation, establish the correct data ownership, configure the edge and verify production dependencies. The update workflow expects a healthy existing stack with the Compose project name `mrh-pdf-hub`. It verifies container labels and the Project-2 data path before activation.

After a verified main push, select **Deploy → Run workflow → main** and approve the production environment. The script takes a VPS-side lock, records each running application image ID under a unique rollback tag and builds isolated release tags. It uses the existing Compose file and VPS environment to recreate only engine, API, worker and housekeeping. It reloads the MRH reverse proxy to resolve the new API address and checks readiness, Redis connectivity and the engine socket. The database, queue, backup service, Tunnel and persistent bind mounts retain their existing state.

Successful deployment records an active Compose override under `.mrh-releases/active.yml`. Use that override for operations on the active application images. From the VPS checkout:

```sh
docker compose -p mrh-pdf-hub -f compose.yaml -f .mrh-releases/active.yml ps
```

A failed build leaves the running installation in place. A failed activation attempts to restore the four captured image references and repeats health checks. Check workflow status and service health if SSH or the VPS itself loses power. The release directory keeps `previous.yml` for that exact attempt. For manual application rollback, choose the reviewed release directory, then run:

```sh
docker compose -p mrh-pdf-hub -f compose.yaml -f "$release/previous.yml" up -d --no-deps --no-build --wait engine api worker housekeeping
docker compose -p mrh-pdf-hub exec -T proxy nginx -s reload
docker compose -p mrh-pdf-hub exec -T proxy wget -qO- http://127.0.0.1:8080/health/ready
```

After successful manual rollback, point `.mrh-releases/active.yml` at the verified previous override. Retain both image sets until acceptance. Pending jobs can be interrupted during replacement. Drain long-running jobs before approving an update.

### Schema compatibility

The workflow compares the migration module in the running API image with the candidate and requires an unchanged production Compose contract. It runs no database migration. Stage a migration or infrastructure change separately using the [recovery rehearsal](RECOVERY.md). Introduce optional fields with defaults and verify old and new images against the upgraded data before enabling new writes. Keep existing identifier and path representations. Remove obsolete fields only in a later owner-approved maintenance release after the rollback window. An application rollback uses the same database and files. Restoring data is a separate recovery operation.

### Release publication

An authorized owner creates and protects the version tag on a commit with successful main push runs, then dispatches **Release** from main with the exact tag and approves the release environment. The workflow creates a GitHub release, attaches its generated changelog and references both successful builds. Production updates require a separate Deploy dispatch.

## Local checks

The CI artifact can include frontend lint/type/build logs, Ruff and workflow diagnostics, a pytest log, JUnit tracebacks and a short gate status file. A command that fails inside the logging helper still fails the job. Installation steps use the standard GitHub job log. The private artifact expires after three days.

Run `npm ci --ignore-scripts`, `npm run lint`, `npm run typecheck`, `npm run build`, `ruff check app deploy tests`, and `actionlint` from the repository root. Run Bash syntax validation on every deployment script. Set `MRH_INTEGRATION=1` for pytest and install the native dependencies listed in the deployment guide. On a disposable Linux Docker host run `sudo .venv/bin/python deploy/validate_stack.py`. The [verification report](VERIFICATION.md) records actual local execution and outstanding remote checks.

### Cloud integration credential

Set `ATLAS_TEST_URI` only in the reviewed `atlas-integration` GitHub environment. Restrict branches and require approval before running changed code with credentials. Use database-specific test roles and approved runner network access as described in [deployment](DEPLOYMENT.md). Fork and Dependabot PRs do not receive this credential. Missing access fails the mandatory cloud gate with BLOCKED. The native document tests, Docker image builds, scanner and independent proxy recovery probe can run without Atlas. The six production SSH secrets remain separate.
