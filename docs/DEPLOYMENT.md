# Project-2 deployment and recovery

## Preflight

Use a separate source directory, for example `/home/mrh123/apps/mrh-pdf-hub`. Persistent data belongs under `/home/mrh123/data/Project-2`. The supplied Compose project is named `mrh-pdf-hub`. The production overlay publishes only the proxy on loopback. Port 18746 is the default. Leave existing Project-1 services and configuration in place.

On the target VPS, inspect available resources and current services before assigning capacity:

```sh
uname -m
nproc
free -h
df -h /home/mrh123
ss -ltn
docker version
docker compose version
docker compose ls
```

Production and the disposable Linux stack use `compose.low-memory.yaml` over the base Compose file. The scheduler and engine each allow one document job. The API uses one process. A 96 MiB scratch filesystem, capped native threads and one collection at a time for database tools bound conversion and backup pressure. Large documents can reach the engine limit. Keep the isolated engine and OOM checks enabled.

The production overlay stack uses compose.yaml, compose.low-memory.yaml, compose.compact.yaml and compose.production.yaml in that order. One API process hosts the scheduler and mail threads. The engine remains network-isolated. Docker caps the API at 128 MiB, engine at 96 MiB, backup at 24 MiB, Redis at 16 MiB and proxy at 12 MiB. The 276 MiB total plus 80 MiB host headroom requires 356 MiB available. Admission checks free swap independently and requires two successive low-pressure readings. Conversion bursts can use bounded swap and can be slower. A failed smoke test or memory stability check rolls activation back.

The separate staging check covers image import and the one-shot Atlas initializer. After scanning and digest verification, the runner uses the server image to initialize an empty database or verify a recognized installation. This command runs with no host mounts and an 80 MiB memory cap. Production service startup still requires full admission. Existing database migrations require a verified snapshot.

 Allow Atlas DNS SRV/TXT resolution and outbound TLS traffic from the service host to the Atlas deployment. Use fixed, allowlisted egress or a supported private endpoint. Keep the PDF engine network disabled.

## Initialize

1. Install current Docker Engine with Compose v2 and BuildKit support for checksum-verified remote assets. Use the deployment account for source and restrict the environment file to the owner.
2. For a manual installation run `python3 deploy/init_env.py` once from the source checkout. Prepare the private file before starting Deploy on an empty host. It creates `.env` with a random Redis password and a Fernet key and refuses to replace an existing file. Keep a private recovery copy of these values.
3. Set the values below in `.env`. Use the exact HTTPS origin with no trailing path. Never commit the file.
4. Deploy runs the storage preparation inside the scanned server container. For a manual installation run `sudo bash deploy/prepare.sh`. It initializes only the Project-2 tree. Existing directories with different ownership require review. The application and engine run as UID/GID 10001. Redis uses its image service account. Confirm image UIDs before switching images.
5. Validate `docker compose config --quiet`. Rendering the whole effective configuration can expose secrets in terminal logs.
6. Use the gated Deploy workflow on main for the initial build and rollout. The migration service applies the existing validators, indexes, TTL policies and defaults to Atlas. App settings use insert-only defaults.

| Setting | Owner action |
| --- | --- |
| `PUBLIC_ORIGIN` | Set the final owner-controlled HTTPS origin. Verification links and same-origin checks use it. |
| `DATA_KEY` | Keep the generated key private. It protects queued message bodies and sensitive processing options. Rotating without a migration makes in-flight ciphertext unreadable. |
| `MONGO_URI` | In Atlas choose Database Access, create a database user, then Connect / Drivers / Python. Use the SRV address, percent-encode credentials, and select `mrh_pdf_hub` or omit the database path. Grant readWrite and dbAdmin only on that database for migrations, validators and indexes. Atlas must support transactions and collMod. Test the selected plan before cutover. |
| `REDIS_PASSWORD` | Generated locally. Coordinate rotation with the Docker Redis service. |
| `ADMIN_EMAILS` | Use a comma-separated allowlist of owner addresses. Run the gated migration after adding an owner. |
| `TRUST_TUNNEL_CLIENT_IP` | Leave at 0 unless the proxy exclusively receives trusted client IP headers. |
| `SMTP_USER`, `SMTP_PASSWORD`, `OWNER_EMAIL` | Configure the Gmail sender, Google App Password and monitored owner inbox. Delivery uses STARTTLS on port 587. The app queues messages, retries up to four attempts and logs delivery state. [Google App Passwords](https://support.google.com/accounts/answer/185833) |
| `NVIDIA_API_KEY`, `NVIDIA_BASE_URL` | Supply an approved hosted NVIDIA endpoint and key. Configure the exact model, budgets and availability in AI Management after confirming terms and quota. [NVIDIA model catalog](https://build.nvidia.com/models) |
| Signature trust | Mount an owner-approved PEM trust bundle read-only in the engine container and set `SIGNATURE_TRUST_BUNDLE` to its in-container path. A certificate can be intact and cryptographically valid while remaining untrusted. |

For Linux local development, use `PUBLIC_ORIGIN=http://127.0.0.1:8000` and run `docker compose -f compose.yaml -f compose.local.yaml up -d --build`. This overlay exposes only the reverse proxy on loopback. It uses the same absolute Project-2 bind mounts. Choose a development host or the disposable preview for separate data.

## First Atlas initialization

Deploy checks the target before migration and verifies settings, indexes, the owner role and the catalog. To initialize an empty database separately, run the following from the project root on an Atlas-allowlisted workstation with Python 3.12. Use the production database user with readWrite and dbAdmin on `mrh_pdf_hub` only. Keep the URI out of shell history. The program reads `MONGO_URI` or prompts privately. It refuses other databases and unknown existing collections. A repeat manual run verifies a recognized installation without migrating it. Only a gated update runs migrations on an existing installation after backup.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
read -r -p 'Owner email allowlist: ' ADMIN_EMAILS
export ADMIN_EMAILS
.venv/bin/python -m app.bootstrap
```

On Windows with the project environment installed, use `$env:ADMIN_EMAILS = Read-Host 'Owner email allowlist'` followed by `.\.venv\Scripts\python.exe -m app.bootstrap`. An interrupted first migration requires inspection before retry. The initialization command never drops a database. No user password is created.

## Validate the Linux stack in isolation

Use a separate Atlas project or cluster for testing. Create a dedicated account with readWrite and dbAdmin on just `mrh_ci_suite`, `mrh_ci_suite_restore`, `mrh_ci_stack`, `mrh_ci_stack_restore` and `mrh_ci_preview`. Select `/mrh_ci` in `ATLAS_TEST_URI` or use the Atlas Drivers URI with an empty database path, which defaults to the same test base. The test harness derives these five database names, leases an empty namespace and cleans up only the database it leased. It refuses occupied namespaces. A crashed run may leave an occupied test database for operator inspection. A separate base such as `mrh_ci_team2` can be used with matching grants.

Set `ATLAS_TEST_URI` through a secret manager. Run `sudo --preserve-env=ATLAS_TEST_URI .venv/bin/python deploy/validate_stack.py` on a disposable Linux Docker host. Its proxy port, Redis, files, backups and Compose project are isolated. CI uses the same command. Restrict Atlas network access to the approved runner egress. Use a runner with controlled egress if the hosted runner network cannot be safely allowlisted.

## Existing host tunnel and initial owner access

The existing Ubuntu connector must route the PDF Hub hostname to its local HTTP proxy on loopback. The default port is 18746. A nonstandard port supplied in PUBLIC_ORIGIN sets the local port, subject to collision checks. Port 4000 and privileged ports are reserved. The external site uses standard HTTPS. For a loopback-only origin, set the non-secret Actions variable PDF_HUB_PUBLIC_HOSTNAME to the visitor-facing DNS name or provide an existing unique local ingress rule for that endpoint. Deploy adds `compose.production.yaml` after the low-memory overlay. It rejects other published ports and checks for a collision before activation. For a connector with its own network namespace, host loopback is unreachable unless separately routed. Verify this before rollout. Leave unrelated hostname routes unchanged. Check `curl -fsS http://127.0.0.1:18746/health/ready` on the VPS (substitute the configured backend port) and the same path over the public HTTPS hostname.

Register the allowlisted address, verify the email, sign in at `/login?next=%2Fadmin` to open `/admin` (including during maintenance). Every admin request requires a current native session, an unblocked verified user, the configured email allowlist and an enabled super_admin role. The app ignores edge identity headers. Any existing upstream access policies can remain in place.

Use the console to set the UPI recipient and ID, upload the actual QR, confirm Monthly and Yearly prices, set retention and resource limits, review contact/legal copy and enable only authorized AI models. Every new QR replacement requires checkout confirmation again. A pending UPI order retains the QR version that was active when it was created. Check the receiving bank account before approval. Record a refund only after its bank transaction has completed.

The owner can enter or replace an NVIDIA key in AI Management. The encrypted console value takes precedence over the environment fallback. Keep the matching `DATA_KEY` with the private recovery material.

## Operations

- Check `docker compose ps`, `docker compose logs --tail=100 api worker housekeeping engine backup`, `/health/live`, `/health/ready` and the owner dashboard. Test a real job to verify the native worker.
- Update source and build replacement images while retaining the same Project-2 directories and secret values. Rerun migrations and inspect the service health and a known record after replacement.
- Stalled uploads or processing leases are released by housekeeping. Queue notifications may be retried safely because MongoDB atomically claims queued jobs. A failed native transformation can be resubmitted after correcting the document or settings.
- The output download checks owner, job status and expiry on each request. The sweeper deletes expired job directories. After a service outage, residual files are removed when housekeeping resumes. Proofs, receipts and support attachments have separate private directories.
- Outbox delivery is at least once. A connection failure immediately after Gmail accepts a message can cause a retry. A stable Message-ID, per-event outbox keys and delivery logs help diagnose duplicates.
- Keep security decisions and recovery history private to the owner. Application job history and public metrics contain no document contents. Use the administrative audit, provider-usage and SMTP views for operational investigation.

## Logical backups and isolated recovery

The backup container uses MongoDB Database Tools against Atlas. See [recovery](RECOVERY.md) for tier limitations and coordinated filesystem recovery.

## Tests

Install `requirements-dev.txt`, MongoDB Database Tools, LibreOffice, Tesseract, Playwright Chromium and Java/veraPDF. Export the dedicated `ATLAS_TEST_URI` and `MRH_INTEGRATION=1`, then run `python -m pytest -q tests`. Redis connectivity is exercised in the Docker and CI jobs. A credential-free run of `python -m pytest tests/test_documents.py tests/test_atlas_config.py tests/test_atlas_archive.py` covers native documents, URI validation and offline archive safeguards. Integration acceptance requires all mandatory tests with zero skips.

## Owner acceptance before public launch

- Confirm the intended VPS, free resources, domain, private data tree, container permissions and port availability. Build on the target architecture. Recreate the service containers and verify persisted test records and file ownership.
- Exercise signup, verification, password recovery and owner notifications with the configured Gmail account. Confirm SPF/DKIM settings and actual delivery.
- Verify edge MFA on all admin paths, direct-origin isolation, owner removal, and ordinary login without an Access challenge.
- Upload the actual UPI QR. Review the recipient and price snapshot, approve a real received low-value payment, download the correct receipt and reconcile the subscription expiry.
- Confirm NVIDIA commercial permissions and endpoint limits. Exercise rate limiting and actual model output with consented, non-sensitive documents. Review smart suggestions before approving final outputs.
- Inspect the first scheduled backup, run the isolated restore, and rehearse recovery together with an owner-controlled copy of the private files.
- Review conversion quality on representative documents, fonts, Hindi OCR, signature trust, accessibility, policies and capacity. The target VPS, real bank, live SMTP, live inference and edge MFA need owner-environment verification.

## Existing installations and repeat deployments

Use [CI/CD](CI-CD.md) to configure the trusted self-hosted runner, main-branch gates and rollback. Complete storage preparation before the first deployment.

The API reads an optional owner-supplied `brand.png`, `favicon.png` or `toolkit.png` in the read-only Project-2 Branding mount and otherwise serves the bundled asset. The application, access denials and worker events use separate rotating logs below Project-2/Logs. Each stream retains its current 1 MiB file and up to three rotated files. These operational events contain fixed labels and status codes. Detailed owner audit records and hot application settings live in MongoDB. The engine socket uses Config. The existing source checkout's private `.env` remains operator-managed and must accompany the [coordinated recovery set](RECOVERY.md).

Run `python deploy/preview.py --smoke` to verify a guest upload and rotation with a disposable loopback installation. Use `python deploy/preview.py` to interact with the UI. For hardware qualification, follow the [worker benchmark procedure](PERFORMANCE.md). Compare real Office latency and queue depth before increasing worker count.

## Obtaining external credentials

- In Atlas, create a database user scoped to the intended database and cluster. Use Connect, Drivers, Python to copy the SRV template. Store the production URI in the private VPS file or protected production environment and a different test URI only in the approved test environment. Allowlist their respective egress IPs. [Atlas database users](https://www.mongodb.com/docs/atlas/security-add-mongodb-users/)
- Enable two-step verification for the Gmail sender and generate an App Password if the account permits it. Use the sender as SMTP_USER and a monitored mailbox as OWNER_EMAIL. [Google App Passwords](https://support.google.com/accounts/answer/185833)
- Reuse the existing tunnel. The application needs no connector or Access secrets.
- Sign in to the NVIDIA API catalog, select the approved model and generate its API key. Check quota before enabling inference. [NVIDIA API catalog](https://build.nvidia.com/)
- The owner supplies the UPI recipient details and QR in the admin dashboard.
