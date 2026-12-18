# MRH PDF Hub verification

## Current production gates

Main commit `7c1ee6e` passed [all 80 CI tests](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/50332762669) and [Security, all six image scans and live Atlas recovery](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/50332762744). [Deployment](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/50332762816) reached Public-server-1 and stopped before activation because the dedicated directory was missing. The first-install workflow now prepares the directory and protects existing keys.

The [hosted Atlas recovery job on dd53de7](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/50323731127/job/155233671401) passed with the dedicated test credential. It verified the isolated worker, Redis, a real PDF rotation, persistence after service recreation, private downloads, backup and restoration. The [image scan](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/50323731127/job/155233671044) identified two new HIGH findings in each of the two backup binaries. The follow-up build uses x/net v0.64.0 and retains the HIGH and CRITICAL gate.

## Earlier verification

Hosted run [49170498640](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49170498640) passed the six-image build, network-isolated native engine tests, proxy recovery and HIGH/CRITICAL Trivy threshold on Ubuntu 24.04. Server, backup and engine each cleared their previously recorded findings. The Atlas stack-and-recovery job stopped at the missing dedicated test credential. [CI](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49170498653) also stopped at that gate. No live restore, production rollout or public health result has been established. Earlier results below describe the revisions tested at the time.


## Atlas-only change

The base checkout is `5badb9f4a0b9b31d18791e7f93d661350742f969`. The original main CI run succeeded and the Security stack test failed after container recreation. The hosted log shows the proxy restarted and the second readiness probe timed out 90 seconds later. The validator retained a dynamically allocated host port across the restart and discarded individual errors. Nginx also resolved its literal API upstream only at startup. The new validator re-discovers the published listener, tests backend recovery before restarting the proxy and captures redacted service logs on failure. The independent Linux proxy test records published ports on both sides of the restart. [Original Security failure](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49075007528)

The application now requires Atlas. Compose no longer provisions or mounts a local MongoDB server or keyfile. Existing data and historical archive files remain in place. The schema, TTL indexes and transactions retain their existing definitions. The cloud-only release requires a dedicated Atlas test account and a separately rehearsed production cutover. Earlier local replica-set results below are historical.

### Executed branch checks

| Status | Evidence |
| --- | --- |
| VERIFIED | Windows ran 39 tests with zero failures and 35 explicit skips (Atlas or unavailable native tools). Ruff, pip consistency and npm lint, typecheck and build passed. The Ubuntu runner passed all 42 native-document and Atlas configuration cases. |
| VERIFIED | The Linux proxy probe retained host port 32768 across API recreation, then Docker reassigned the proxy to port 32769 on restart. The old validator captured the first address only. The updated probe downloaded readiness from the new listener. This reproduces the host-port fault. Pre-fix logs did not include individual socket errors or assigned port numbers. |
| VERIFIED | The server, engine and backup images built. Dependency audits and Gitleaks passed. |
| FAILED | Trivy found HIGH and CRITICAL issues in the initial image set. A subsequent image revision updates the OS base and packages and scans every resolved runtime target. See the head run for the remaining findings. |
| BLOCKED | No dedicated Atlas test secret is available. The live suite, transactions, indexes, browser, backup/restore and private-file restart rehearsal require the protected environment. Cloudflare, Gmail, NVIDIA and bank acceptance require owner accounts. No production deployment was requested or executed. |

[Linux CI at 588da60](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49101841953) and [Security and proxy evidence at 588da60](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49101842003). The seven earlier Security failures on main and dependency PRs reached the same stack step. The separate failed CI run on Dependabot PR 5 upgrades TypeScript from 5.9 to 7 and reports frontend type errors under that compiler. The application branch retains its existing lockfile. [TypeScript upgrade check](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49075129322).

Changed code spans Atlas settings and archive tooling, database/preview/test initialization, Compose, container packaging, Nginx, storage preparation, deployment guards, CI/Security/Docker workflows, tests and the operating guides. Local provisioning and legacy backup/restore scripts were removed. The complete reviewed file list and current commit-specific runs are available on [PR 7](https://github.com/MRH-Studio/mrh-pdf-hub/pull/7/files).

On application revision `7d1dc3e2ee47156c7671a2e31a402e0dfdce4c33`, the revised Debian 13 images built and the proxy probe passed. Redis, proxy and Tunnel each returned zero HIGH/CRITICAL findings. The server returned 47 HIGH, the engine 93 HIGH and one CRITICAL, and the backup 49 HIGH. The engine CRITICAL finding was Debian's libxml2 CVE-2026-6653 with no fixed package version in the report. Two backup findings were the same fixable x/net dependency embedded in mongodump and mongorestore. The next revision rebuilds both clients from the upstream 100.20.1 commit with x/net v0.62.0 and uses that build for the backup image and cloud tests. Remaining distribution findings continue to fail the production gate. [Image reports and Linux build](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49102847164) and [42 native tests and blocked Atlas suite](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49102847101).

### Release gate after remediation

Revision `19b6edd8e18023c2dcc8388f3ea0c5be38daa7fd` built all six Linux image targets. The two x/net findings disappeared. Trivy reported 47 HIGH for the server, 47 HIGH for backup, and 93 HIGH plus one CRITICAL for the engine. Redis, Nginx and Tunnel each reported zero HIGH/CRITICAL findings. None of the remaining findings listed a fixed package version in the scan. The unchanged threshold correctly failed Security. [Download the six image reports from the Security run](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49132555533).

The native and configuration checks passed on Linux. The credential gate failed explicitly. Atlas connectivity, migrations, the full 44-tool browser/API suite, worker/Redis integration, live archive restore and production rollback remain **BLOCKED**. Provide the protected test credential, verify runner network access and rerun the checks. The patch does not authorize a deployment. [CI run](https://github.com/MRH-Studio/mrh-pdf-hub/actions/runs/49132555398).

Three additional offline tests exercise archive retention with a failed dump, preservation of historical archives, temporary credential handling, production-target refusal and checksum rejection. They use local fixtures and a stub Database Tools command. The live backup test continues to require Atlas. The final Windows collection ran 77 cases in 41.90 seconds with 42 passed, 0 failed and 35 skipped. The skips require Atlas or unavailable Windows native tools. The two warnings came from Starlette and pyHanko.

## Historical scope and evidence

The supplied directory arrived without Git metadata. A local repository now exists on `main` with no remote and no historical commit. Git cannot identify the old 33-file diff from this snapshot. The verification used the existing source, temporary databases, generated files and test identities.

## Current hardening results

The complete Windows run finished with **66 passed, 0 failed, 0 errors and 0 skipped** in **460.57 seconds**. The local JUnit record is `.private/final-all-66.xml`. It covers 34 document and native-process cases, 21 service cases, eight policy and provider cases, one browser journey, one capacity test and one backup/restore test. Two dependency deprecation warnings appeared, one in the Starlette HTTP test client and one for a DSA import in pyHanko. Neither interrupted a test.

After the final changes to owner authorization, all 31 service, policy, browser and recovery tests passed again in 339.24 seconds, including the check of every documented admin API method. The graceful worker shutdown and three simultaneous Office uploads passed in a separate native rerun. Their reports are `.private/final-owner-gates.xml` and `.private/final-worker-shutdown.xml`. These are reruns of tests included in the 66-test count.

[The feature matrix](FEATURE_MATRIX.md) lists all 44 catalog entries and their individual output checks. [Performance](PERFORMANCE.md) documents the 1 to 50 user measurements. [Security](SECURITY.md) and [CI/CD](CI-CD.md) distinguish local evidence from hosted checks.

- Chromium exercised all 44 routes and the 19 owner-console sections. The browser submitted a real compression, downloaded its result, and saved an announcement. Additional service tests exercised hot settings, quota competition, manual payment renewal, support escalation and a saved workflow restored from a real database dump.
- Fixed direct navigation to the authenticated workflow builder during session initialization and released unused output storage when queued jobs are cancelled. The cross-tool lifecycle test checks all 44 entries against those private-access and cleanup boundaries.
- The standalone loopback preview smoke check passed with its own authenticated database, worker process, HTTP upload and private download. It inspected the resulting PDF rotation.
- A fresh OSV query reported zero matching advisories for 62 installed Windows Python runtime packages. Full Ruff diagnostics have been resolved. Frontend lint, type checking and static packaging passed. Local workflow and Compose checks validate configuration. The first GitHub Actions run, Linux container image scan, VPS rollout, rollback and live providers remain outstanding.
- npm reported zero vulnerabilities. Gitleaks reported zero findings across 90 Git-eligible source files. Local checks passed for all five workflows, the four Dependabot ecosystems, Bash syntax, ShellCheck, frontend packaging, Python compilation, pip dependency consistency, release tag validation, documentation links and the catalog-to-matrix mapping.

## Earlier 56-test baseline

The complete run after the Office fix passed all **56 tests** in **560.5 seconds**, with zero failures, errors or skips. It covered 33 document tests, 17 service tests, four policy tests, one browser journey and one backup-and-restore integration test. Its JUnit record is `.private/release-9fe1f50b0083434ab9e90fc76e7f999b.xml`.

The subsequent advisory check matched the original Pillow pin. After installing 13.0.0, a repeat OSV query returned **zero advisory matches across 62 installed Python runtime dependencies** on Windows. The package list and result are in `.private/release-advisories.json`. The Linux image, operating-system packages and native binaries require a separate scan after building the deployment image. [OSV advisory database](https://osv.dev/)

**Earlier result with Pillow 13.0.0: 56 distinct tests passed, zero failed, zero skipped across the successful runs.** The JUnit reports are `.private/pillow13-documents.xml` (30), `.private/pillow13-office-final.xml` (3) and `.private/pillow13-integration.xml` (23). The integration group includes a real browser, MongoDB replica set, dump and isolated restore.

An earlier concurrent Windows run passed Excel and PowerPoint. The Word test and a separate preview Word job reached the 180-second deadline while both were running. A follow-up check verified that the Windows timeout handler stops the launcher and its native descendants. All three Office imports then passed sequentially in 133.4 seconds. Release timing and supported concurrency still need measurement on the target hardware.

Python syntax and undefined-name checks passed, as did JavaScript and Bash syntax checks, dependency consistency and local documentation links. At that point the broader Ruff rule set reported 60 diagnostics, including 36 import-order findings. The upload helper accepted JPEG, PNG and WebP fixtures and rejected a GIF in a direct decoder check.

## Corrections made during validation

- Corrected backup error handling so a failed command exits the dump attempt before retention runs. Added one-shot execution for recovery checks.
- Enforced nested tool limits and corrected storage accounting after completion. Kept cancellation and completion from consuming the same reservation twice.
- Fixed pending registration credential replacement and token invalidation. Protected owner settings against stale saves. Added encrypted NVIDIA credential replacement and separate worker and housekeeping heartbeats.
- Corrected the engine temporary mount in Compose and made worker startup wait for the engine socket. Configured Redis to run with the prepared data directory's service UID.
- Fixed three Office imports that exited without producing a PDF in a long Windows job path. The converter uses an isolated short profile on Windows, disables first-run UI and graphics acceleration, and selects each Office format's PDF export filter. Each corrected output contained the expected fixture text.
- Updated Pillow from 12.3.0 to 13.0.0 after the runtime dependency scan identified affected image decoders. Restricted uploaded-image detection to the three accepted formats, JPEG, PNG and WebP. [PyPI release metadata](https://pypi.org/pypi/Pillow/12.3.0/json)

## Verified locally

| Area | Evidence |
| --- | --- |
| Browser and private downloads | A real Chromium-based browser opened the directory and 44-entry menu, navigated with the keyboard, uploaded a PDF and downloaded the processed result. Layout checks covered 390, 768, 1024, 1440 and 1672 pixels. The browser also registered a user, verified the link from the test outbox, logged in, created a support ticket and saved a workflow. |
| Local preview and worker | A loopback server accepted a guest rotation job. Its background worker picked it up from MongoDB and returned one page rotated by 90 degrees. A fresh preview with the final dependencies also accepted a DOCX over HTTP, converted it in the background and returned a one-page PDF with the expected text in 43.1 seconds. The smoke result is in `.private/preview-release.json`. The preview uses its own authenticated database and MongoDB polling. |
| Accounts and owner access | Tests exercised session ownership, cross-origin rejection, email-token renewal, password recovery and signed owner assertions. An unauthenticated request could not replace the inference credential. The owner could replace it, and neither the secret nor its encrypted representation appeared in tested responses. Settings rejected an outdated revision. |
| Payments and entitlements | The real replica-set tests exercised tier limits, trial reservations, batch policy, order submission and owner review. Payment tests use generated proof and test transactions. A bank operator must still reconcile each real UPI transfer. |
| Documents | Generated fixtures exercise page operations, exports, OCR, validated PDF/A, form creation, filling and flattening, redaction and digital signature integrity. Tests inspect the resulting pages, fields, archives or reports. Fixture results apply to the formats and limitations in the API guide. |
| MongoDB backup and recovery | The deployed backup script ran four times. The test checked retention of the newest three archives and their SHA-256 sidecars. A failed dump preserved the previous archives. A separate MongoDB process restored the newest archive with oplog replay. The expanded test compares source and restored settings, user and saved workflow records and checks all 44 tool policies. |
| Deployment configuration | Docker Compose parsed the production profile and isolated validation overlay. Checks covered private service ports, engine network isolation, its read-only root, and the size and permissions of its temporary filesystem. |

## Owner and host acceptance

| Item | Outstanding verification |
| --- | --- |
| Linux Docker and VPS | Run the staging command in the deployment guide. It builds the images and exercises the production worker socket, Redis, reverse proxy, backup container, isolated restore and persistence after container recreation. Docker Engine and a target VPS were unavailable in this environment. Measure capacity with representative documents on the target host. |
| Gmail | Supply the sender, App Password and owner inbox. Deliver and open verification and recovery messages, and confirm owner notifications. The local tests checked queued messages and tokens. |
| Cloudflare | Supply the hostname, Tunnel token, Access issuer, audience and owner allowlist. Verify MFA and the admin routes through the edge, and confirm the origin is private. Local tests checked signed assertions with fixture keys. |
| NVIDIA | Supply an approved endpoint, model, credential and quota. Exercise consent, a real provider response and usage reporting. The integration suite used controlled provider responses. |
| UPI | Set recipient, UPI ID and actual QR, confirm prices, then verify an approved payment against the receiving bank before opening checkout. |
| Signature trust and private storage | Configure approved trust roots if trusted-signature verdicts are required. Restore the matching private files and encryption key alongside MongoDB during a recovery rehearsal. Database archives contain no uploaded PDFs, receipts or payment proofs. |

## Implementation limits

MongoDB record references use 128-bit hexadecimal strings. The original schema called for BSON ObjectIds. These identifiers are used across job ownership, sessions, financial records, URLs and filesystem paths. Retaining their type preserves existing references and application rollback. A BSON conversion would require a coordinated mapping of foreign keys, paths and clients with a separate recovery rehearsal. The frontend uses browser JavaScript modules. Workflows support linear chains. Office exports have documented layout and editability limits, and PDF/A conversion rasterizes pages. Native conversion, signature and OCR results depend on the input, fonts, language packs and trust material.

See the [deployment and recovery instructions](DEPLOYMENT.md) and [API and conversion limits](API.md).
