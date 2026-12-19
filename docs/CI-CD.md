# GitHub Actions and VPS updates

The checkout contains five workflows. CI and Security run on pull requests into `main` and pushes to `main`. Security calls Docker validation once. A manual Docker run is also available. A push to main or a manual dispatch can request production deployment. Version tags use a separate release workflow.

| Workflow | Required evidence |
| --- | --- |
| CI | Node 24 installs the npm lockfile, lints the existing browser modules, checks their types and packages the static frontend. Python 3.12 installs the pinned requirements, runs Ruff and executes the entire test suite. Pytest leases dedicated Atlas suite and restore namespaces. Redis runs as a job service. Chromium, LibreOffice, Tesseract, Java and the pinned veraPDF CLI run on Linux. Missing mandatory tests, skips and nonzero commands fail the check. |
| Security | Audits the installed Python dependency graph and npm lockfile. Gitleaks scans Git history with redacted output. The Security gate requires the dependency and container jobs to succeed. |
| Docker validation | Builds server and engine targets locally, checks both Compose profiles, exercises a temporary Linux stack, verifies a private download after service recreation, runs a database dump/restore and scans application and infrastructure images. High or critical image findings fail the job. |
| Deploy | Accepts main pushes and manual dispatches from main. Looks up successful CI and Security **push runs for the exact commit** before entering the production environment. One production rollout runs at a time. |
| Release | Validates the requested existing version tag, its ancestry and the tagged commit's CI and Security runs. Publishes generated notes and a downloadable changelog with links to those runs. |

## Owner setup on GitHub

1. Use an owner-controlled private repository. Connect this local checkout only when publication is authorized. Commit the reviewed sources and lockfile. GitHub needs the workflow files on its default branch for manual dispatch.
2. Select standard GitHub-hosted Ubuntu runners, default read-only token permissions and approval for outside contributors. Disable paid overages or configure a zero-spend stopping budget before enabling Actions. Set a short artifact retention policy. The artifact step uploads reports only in private repositories. Anyone with repository read access can download them during retention. GitHub does not provide a separate per-reader ACL for a normal workflow artifact. [Artifact access](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)
3. Protect main. Require a reviewed pull request, current CI checks, Security checks, and approval of changes to workflows, deployment code, Dockerfile and dependencies. Disable force pushes, deletion and bypasses. Run the checks once so their names appear in the required-check selector. Protect version tags matching `v*` against update/deletion and restrict creation to release owners.
4. Create environments named `production` and `release`. Restrict both to main, configure required owner review and prevent self-review where the plan supports it. Confirm the gates before enabling dispatch. Grant production deployment access only to trusted release owners. [Secure workflow configuration](https://docs.github.com/en/actions/reference/security/secure-use)
5. Enable Dependabot for the four ecosystems in `.github/dependabot.yml`. Review upgrades with both CI and Security. Actions use release commit SHAs. The CLI installers verify SHA-256 before extraction.

Private repositories draw from the account's included monthly runner usage. Storage accrues over time and plan allowances can change. Review the owner's Billing dashboard for actual remaining minutes and storage. Standard-hosted public runners have different terms. This project uses bounded job timeouts, no scheduled builds, one image-validation run per Security workflow and three-day reports. A successful local check consumes no GitHub Actions minutes. [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

## Production on the existing VPS runner

Give this private repository access to the existing Linux runner `Public-server-1` (label `self-hosted`). The organization owner should scope runner-group workflow access to `MRH-Studio/mrh-pdf-hub/.github/workflows/deploy.yml@refs/heads/main`, preserving existing LMS allowances. A label selects a runner but does not restrict which repository workflows can target it. Verify the repository's Actions / Runners list and the organization's runner-group repository and workflow policies before granting access. PR, Atlas, security and release jobs use GitHub-hosted Ubuntu.

The production environment needs no host connection secrets. The runner uses its local Docker socket. Give its OS account read access to the private environment file and write access to the dedicated release directory. Prepare `/home/mrh123/apps/mrh-pdf-hub/.env` on the VPS with mode 0600 or 0400. Set the provider credentials there and rerun Deploy. Existing data or containers require the original environment file. Keep DATA_KEY and REDIS_PASSWORD there. During deployment only, seven same-named GitHub secrets supply explicit deployment settings through MRH_DEPLOY_ environment variables. These are MONGO_URI, ADMIN_EMAILS, OWNER_EMAIL, SMTP_USER, SMTP_PASSWORD, PUBLIC_ORIGIN and NVIDIA_API_KEY. Prefer production environment secrets over repository-wide secrets. An explicitly supplied Actions value takes precedence in memory. The VPS file supplies missing values and retains the storage keys. The trusted runner requires the GitHub MONGO_URI secret. PDF_HUB_PUBLIC_HOSTNAME is an optional Actions variable for separating the visitor-facing DNS name from a local PUBLIC_ORIGIN endpoint. The workflow never rewrites the file. Manual Compose recreation requires equivalent settings in the private file or the process environment, including during manual rollback. See the [deployment guide](DEPLOYMENT.md) for settings and storage ownership. The scanned server image prepares missing directories using only the Project-2 bind mount. The runner needs Bash, Git, Python 3.8+, Docker Compose v2.24.4 or later, cgroup v1 or v2 with memory, OOM and swap accounting, iproute2, util-linux, curl and x86-64 Linux.

On main push, or **Actions / Deploy / Run workflow / main**, a hosted job checks the current main SHA and waits for that SHA's CI and Security push runs. Both require live Atlas checks. GitHub supplies the short-lived read-only job token. The deployment runner accepts only the verified current main SHA. The production environment gates admission to the existing runner. The runner checks its assigned name before checkout. It inventories the host and verifies bind mounts, namespace, capacity and the exclusive loopback proxy binding (18746 by default). The VPS checks its private environment, memory pressure, memory and disk capacity before staging a release. Staging requires a validated database target and enough resources to import and run the initializer. Service activation has a separate full capacity and configuration check.

A standard GitHub-hosted Ubuntu runner builds one runtime image for all roles and scans it with Trivy. After successful scans it saves only that image in a gzip archive. The private workflow artifact expires after one day. The VPS retrieves the current run's artifact by ID using the built-in token, checks the archive SHA-256 from the producer, imports the images and rechecks capacity and main SHA. Rerun the whole Deploy workflow if the bundle has expired. Every service runs the same mrh-pdf-hub image tagged by the tested commit. Separate containers keep their own permissions, mounts, network isolation and memory caps. On exit the runner preserves the active and previous good release, and removes unused revision-labelled images plus the exact verified tags of the two failed legacy releases. No volume cleanup runs.

### Backup, verification and rollback

The deploy script serializes changes with a host lock. It takes a scoped logical snapshot of a populated Atlas database while the PDF Hub writers are stopped, verifies the compressed archive and records its checksum under `Project-2/Backups/MongoDB/deployments/`. For an authenticated empty database it proceeds directly to initialization. Existing installations require compatible migrations. Stage migration changes using the [recovery guide](RECOVERY.md). The runner starts the whole production profile, waits for container health and checks proxy readiness plus a guest PDF job through the public HTTPS origin. The runner watches cgroup memory, OOM events, container IDs, restart counts and proxy readiness for another minute. A failed check triggers rollback. Activation then atomically records the matching image override.

After a failed update the runner reuses captured local image IDs and the previous Compose and proxy configuration, starts the services and repeats health checks. A failed first installation removes only the newly created project containers and network. Keep release directories, previous tags, environment and Project-2 storage for recovery. If power loss interrupted the runner after activation began, acquire the same host lock and select the failed attempt directory and previous source recorded in its `previous-source` file:

```bash
cd /home/mrh123/apps/mrh-pdf-hub
exec 9>.mrh-deploy.lock
flock -n 9 || exit 1
attempt=$(realpath ".mrh-releases/$ATTEMPT")
previous=$(cat "$attempt/previous-source")
dc=(docker compose -p mrh-pdf-hub --project-directory "$PWD" --env-file "$PWD/.env" --profile production -f "$previous/compose.yaml")
if [[ -f "$previous/compose.low-memory.yaml" ]]; then dc+=(-f "$previous/compose.low-memory.yaml"); fi
dc+=(-f "$previous/compose.compact.yaml" -f "$previous/compose.production.yaml" -f "$attempt/previous.yml")
"${dc[@]}" up -d --no-build --wait --wait-timeout 300
"${dc[@]}" exec -T proxy wget -qO /dev/null http://127.0.0.1:8080/health/ready
"${dc[@]}" exec -T api python - < "$attempt/deploy/public_smoke.py"
```

This procedure addresses interrupted updates before the active pointer changes. For a deliberate rollback of an already accepted release, revert its changes through a reviewed main commit and the same gates. Database restore is a separate recovery operation.

### Release publication

An authorized owner creates and protects the version tag on a commit with successful main push runs, then dispatches **Release** from main with the exact tag and approves the release environment. The workflow creates a GitHub release, attaches its generated changelog and references both successful builds. Creating a release does not dispatch the Deploy workflow.

## Local checks

The CI artifact can include frontend lint/type/build logs, Ruff and workflow diagnostics, a pytest log, JUnit tracebacks and a short gate status file. A command that fails inside the logging helper still fails the job. Installation steps use the standard GitHub job log. The private artifact expires after three days.

Run `npm ci --ignore-scripts`, `npm run lint`, `npm run typecheck`, `npm run build`, `ruff check app deploy tests`, and `actionlint` from the repository root. Run Bash syntax validation on every deployment script. Set `MRH_INTEGRATION=1` for pytest and install the native dependencies listed in the deployment guide. On a disposable Linux Docker host run `sudo .venv/bin/python deploy/validate_stack.py`. The [verification report](VERIFICATION.md) records actual local execution and outstanding remote checks.

### Cloud integration credential

Store `ATLAS_TEST_URI` in the reviewed `atlas-integration` environment or as a repository Actions secret. Security passes this one named repository secret to Docker validation. An environment secret of the same name takes precedence. Use the environment for branch restrictions and approval controls. Use database-specific test roles and approved runner network access as described in [deployment](DEPLOYMENT.md). Fork and Dependabot PRs do not receive this credential. Missing access fails the mandatory cloud gate with BLOCKED. The native document tests, Docker image builds, scanner and independent proxy recovery probe can run without Atlas.
