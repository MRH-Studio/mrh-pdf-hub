# MRH PDF Hub

MRHStudio’s freemium document platform. **All Your PDF Tools. One Hub.**

The homepage, directory, mega menu, AI menu, conversion and editing categories, and compression panel follow the supplied mockups. The frontend uses responsive HTML, CSS, local DM Sans, and browser JavaScript modules. The logo and isolated PDF illustration come from the supplied homepage reference. Account, checkout, workflow, and administration pages extend the same design system.

## Run locally

Install the pinned Python dependencies and native PDF engines. Set `ATLAS_TEST_URI` in your shell to a dedicated Atlas test credential as described in [deployment](docs/DEPLOYMENT.md). Run `python deploy/preview.py --port 8127` and visit the loopback URL. The preview leases an empty test database, polls it for queued jobs and cleans up its own test data on exit. The Docker stack uses local Redis and Atlas via `MONGO_URI`. The PDF engine has no external network or database credential.

## Production

Route the PDF Hub hostname through the existing Ubuntu tunnel to the loopback proxy, default `http://127.0.0.1:18746`. When a backend port is supplied, the existing connector must use that port. A single release image supplies the isolated runtime containers. The stack contains no tunnel connector. The [deployment guide](docs/DEPLOYMENT.md) covers Atlas initialization with `python -m app.bootstrap`, verified owner login and the 276 MiB compact runtime admission check. [CI/CD](docs/CI-CD.md) describes the separate Atlas test credential and the gated main rollout.

## Product behavior

| Access | PDF operations/day | File size | Pages/job | Concurrent jobs | File retention | Document AI/day | Workflows |
| --- | ---: | ---: | ---: | ---: | --- | ---: | --- |
| Guest | 2 | 5 MB | 20 | 1 | 15 minutes | 0 | None |
| Registered Free | 10 | 20 MB | 200 | 1 | 2 hours | 0 | Two successful lifetime trials |
| Premium Monthly or Yearly | 100 | 30 MB | 500 | 3 | 2 hours | 50 | Included within configured limits |

One MB is 1,000,000 bytes. Multiple input files for Merge count as one operation. Premium batch jobs support up to 20 files by default. The backend enforces individual, aggregate, page, concurrency, daily and working-storage limits. The owner can edit the defaults. Guest accounts are anonymous sessions. A keyed IP identifier also enforces guest limits across fresh sessions and can be shared by people on the same network.

Both Premium periods unlock the same 44 entries. The initial database migration seeds ₹99 monthly and ₹999 yearly. Discount Mode supports a percentage or fixed paise amount and optional UTC start and end times. An order freezes its payable amount, recipient, QR and plan details. Checkout opens only after owner confirmation. A screenshot and unique UTR submit an order for review. Only an authorized owner who verifies the bank transaction can approve it. Approval grants one calendar month or year, extending from the existing paid expiry when appropriate.

The [catalog](web/catalog.json) defines all 14 standard and 30 additional Premium entries. The [engine and API guide](docs/API.md) describes supported formats, parameters, the workflow graph, smart-review steps and conversion limitations.

## Project structure

| Directory | Responsibility |
| --- | --- |
| `web/` | Responsive public interface, private account pages, workflow builder, owner console and local assets |
| `app/main.py` | FastAPI entry point, same-origin checks, security headers, metadata, routing and health endpoints |
| `app/identity.py` | Argon2id credentials, verified email sessions, recovery monitoring and native owner authorization |
| `app/jobs.py`, `app/worker.py` | Streaming upload validation, atomic quotas, queue reconciliation, progress, cancellation, cleanup and mail delivery |
| `app/engine.py`, `app/formats.py`, `app/archival.py` | Real document processing, Office and OCR engines, cryptographic signatures and validated PDF/A |
| `app/inference.py`, `app/exports.py` | Consented NVIDIA requests, grounded excerpts, suggestion review and structured exports |
| `app/billing.py`, `app/operations.py` | Snapshotted UPI orders, receipts, account dashboards, support tickets and owner operations |
| `app/migrate.py` | Versioned, repeatable MongoDB migrations, validators, uniqueness constraints, indexes and owner role initialization |
| `deploy/`, `compose.yaml` | Isolated services, loopback proxy for the existing host tunnel, persistent storage preparation and logical backups |
| `tests/` | Generated document fixtures, real replica-set integration tests, provider error tests, browser flow and restore test |

## Architecture

The public browser calls a same-origin FastAPI API. MongoDB owns account, financial, job and policy records. Redis carries queue notifications. The worker also scans MongoDB for committed jobs whose Redis notification was interrupted. A weighted rotation services Premium, Free and Guest queues. MongoDB transactions reserve concurrent slots and workflow trials before accepting a job. Successful completion consumes a held trial once. Failed or cancelled jobs release it.

On the VPS, document parsing runs in a separate container with networking disabled. The worker submits generated job paths over a private Unix socket. The engine has a read-only container filesystem, bounded scratch storage, process and memory limits, and access to the PDF volume. The engine receives no database, mail or NVIDIA credentials. The worker sends only selected text to the NVIDIA endpoint after consent. Support questions have a separate per-account quota.

## Delivery and verification

The test suite covers all 44 catalog entries across engine, authorization, workflow, batch and provider-contract cases. Tests generate their documents at runtime, sign with a temporary test certificate, inspect outputs, and check for a valid archival report. Browser checks use a real browser, real uploads and authenticated download endpoints. Tests use dedicated Atlas test databases. Test messages stay in the local outbox.

Live Gmail delivery, live NVIDIA output, Cloudflare edge policy, actual UPI receipt reconciliation, and Linux container restart persistence need verification in the owner’s environment. The owner-controlled VPS was unavailable here. Production capacity, the owner’s domain and organization policies also require confirmation. Local test results do not establish production capacity or provider authorization.

- [Deployment, recovery, owner setup and acceptance checks](docs/DEPLOYMENT.md)
- [Local test results and outstanding release checks](docs/VERIFICATION.md)
- [REST API, schema, tool parameters and documented limits](docs/API.md)
- [Dependencies, licenses and external services](docs/DEPENDENCIES.md)

## Release and operations

- [All 44 catalog entries and their verification evidence](docs/FEATURE_MATRIX.md)
- [Worker performance, Office latency and concurrent-user measurements](docs/PERFORMANCE.md)
- [Security controls and external acceptance](docs/SECURITY.md)
- [GitHub Actions, main-commit gates, self-hosted VPS deployment and rollback](docs/CI-CD.md)
- [Coordinated MongoDB and private-file recovery](docs/RECOVERY.md)

Use `python deploy/preview.py --smoke` with the native dependencies installed to run a loopback HTTP upload, private download and output check. For release validation, enable integration tests as described in the deployment guide. Connecting it to GitHub, creating releases and deploying to the VPS are owner-controlled operations.
# mrh-pdf-hub
