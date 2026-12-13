# Project-2 deployment and recovery

## Preflight

Use a separate source directory, for example `/home/mrh123/apps/mrh-pdf-hub`. Persistent data belongs under `/home/mrh123/data/Project-2`. The supplied Compose project is named `mrh-pdf-hub`. The production file publishes no host ports. Leave existing Project-1 services and configuration in place.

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

Budget RAM and disk for MongoDB, its oplog, active document workers, decompressed Office documents, temporary OCR images, proof storage, and compressed local dumps. Measure a representative workload before increasing worker concurrency or file limits. The single-node replica set supplies transactions and local persistence. Multi-host failover requires additional infrastructure.

## Initialize

1. Install current Docker Engine with Compose v2 and BuildKit support for checksum-verified remote assets. Use the deployment account for source and restrict the environment file to the owner.
2. Run `python3 deploy/init_env.py` once from the source checkout. It creates `.env` with random database passwords and a Fernet key and refuses to replace an existing file. Keep a private recovery copy of these values.
3. Set the values below in `.env`. Use the exact HTTPS origin with no trailing path. Never commit the file.
4. Run `sudo bash deploy/prepare.sh`. It initializes only the Project-2 tree and MongoDB keyfile. Existing directories with different ownership require review. The application and engine run as UID/GID 10001. MongoDB and Redis use their image service accounts. Confirm image UIDs before switching images.
5. Validate `docker compose config --quiet`. Rendering the whole effective configuration can expose secrets in terminal logs.
6. Build and start with `docker compose --profile production up -d --build`. The initializer elects a primary, creates a scoped application database user and backup user, and runs the versioned migrations. App settings use insert-only defaults.

| Setting | Owner action |
| --- | --- |
| `PUBLIC_ORIGIN` | Set the final owner-controlled HTTPS origin. Verification links and same-origin checks use it. |
| `DATA_KEY` | Keep the generated key private. It protects queued message bodies and sensitive processing options. Rotating without a migration makes in-flight ciphertext unreadable. |
| `MONGO_*_PASSWORD`, `REDIS_PASSWORD` | Use generated URL-safe values. Rotate service credentials inside the corresponding database and update the application together. |
| `ADMIN_EMAILS`, `CF_ACCESS_ISSUER`, `CF_ACCESS_AUDIENCE` | Supply the exact owner email allowlist, team issuer URL and Access application audience. Rerun the migration after adding an owner. |
| `TUNNEL_TOKEN`, `TRUST_TUNNEL_CLIENT_IP` | Use the owner’s Cloudflare Tunnel token with ingress to `http://proxy:8080`. Set the trust flag to `1` only on the private Tunnel deployment. |
| `SMTP_USER`, `SMTP_PASSWORD`, `OWNER_EMAIL` | Configure the Gmail sender, Google App Password and monitored owner inbox. Delivery uses STARTTLS on port 587. The app queues messages, retries up to four attempts and logs delivery state. [Google App Passwords](https://support.google.com/accounts/answer/185833) |
| `NVIDIA_API_KEY`, `NVIDIA_BASE_URL` | Supply an approved hosted NVIDIA endpoint and key. Configure the exact model, budgets and availability in AI Management after confirming terms and quota. [NVIDIA model catalog](https://build.nvidia.com/models) |
| Signature trust | Mount an owner-approved PEM trust bundle read-only in the engine container and set `SIGNATURE_TRUST_BUNDLE` to its in-container path. A certificate can be intact and cryptographically valid while remaining untrusted. |

For Linux local development, leave the Tunnel profile disabled, use `PUBLIC_ORIGIN=http://127.0.0.1:8000` and run `docker compose -f compose.yaml -f compose.local.yaml up -d --build`. This overlay exposes only the reverse proxy on loopback. It uses the same absolute Project-2 bind mounts. Choose a development host or the disposable preview for separate data.

## Validate the Linux stack in isolation

Use a disposable Linux Docker host with Compose v2 and sufficient disk for building the images. From the project checkout, create a Python environment and install the pinned project dependencies. Run the configuration check first, then the runtime check.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python deploy/validate_stack.py --config-only
sudo .venv/bin/python deploy/validate_stack.py
```

The runtime check generates its own database credentials and uses a temporary data tree, a unique Compose project and a loopback proxy port. It submits a PDF, verifies its rotation, runs a backup and isolated restore, recreates the services, then checks the same private download. It removes its disposable project when it finishes. Save its exit status and output with the release record. A configuration-only pass verifies the Compose model. The runtime check requires a running Linux Docker Engine.

## Cloudflare and initial owner access

Configure a self-hosted Access application covering `/admin`, `/admin/*`, and `/api/admin/*` for the chosen hostname. Require the owner identity and MFA at the identity provider. Normal user login, signup and tools are public routes. Route the hostname through the private Tunnel. Restrict all other origin ingress. Keep API, MongoDB, Redis and the worker socket private.

The browser receives the Cloudflare challenge at the edge. The backend validates the signed assertion against rotating Cloudflare keys, the allowed issuer, the application audience, timestamps, the allowlist and the MongoDB Super Admin role. Open `/admin/login` directly after completing Access setup. The migration creates owner roles from the environment. [Cloudflare JWT validation](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/)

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

The backup container uses `mongodump --oplog --gzip --archive` against the local replica set. It checks free space, writes a private temporary archive, verifies gzip integrity, checks a restore dry run, then publishes the archive and SHA-256 sidecar. It runs every six hours and keeps the three newest completed archives. Failed attempts leave previous successful dumps in place.

From the source directory on the VPS, verify a completed archive against a separate, disposable MongoDB container:

```sh
bash deploy/restore-check.sh /home/mrh123/data/Project-2/Backups/MongoDB/mongo-YYYYMMDDTHHMMSSZ.archive.gz
```

The checker opens no network ports, verifies the checksum, performs an actual `mongorestore --oplogReplay`, checks settings and tool policies, then removes its own disposable container. The default scratch database has 2 GB of tmpfs. Increase it for larger archives. Use matching MongoDB server and database-tools versions for recovery. [MongoDB dump and restore behavior](https://www.mongodb.com/docs/database-tools/mongodump/mongodump-behavior/)

For disaster recovery, stop new writes, restore into an isolated empty installation first, inspect representative accounts, orders and subscriptions, and restore the matching private filesystem files from the owner’s copy. Reconcile payment records and proofs before reopening checkout. Preserve the old installation until the restored state has been accepted. MongoDB dumps do not include PDFs, payment proof images, receipts or support attachments. A filesystem copy taken at a different time may need reconciliation. Same-VPS dumps alone do not cover loss of the VPS. The owner may manually copy the completed dumps and data directory to their chosen destination. The logical dump is the database recovery source. Live raw database files are unsuitable as an ordinary file copy backup.

## Tests

Install `requirements-dev.txt`. Install MongoDB Community, MongoDB Database Tools, LibreOffice, Tesseract and Chromium/Edge for the complete suite. Point `MONGOD_BIN` and `BROWSER_EXECUTABLE` at local installations as needed. `VERAPDF_CLI` can name the validator executable or CLI JAR. A JAR requires Java on `PATH`. The Linux engine image installs the CLI from the pinned upstream archive. [veraPDF installation guide](https://docs.verapdf.org/install/)

```powershell
$env:MRH_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q tests
```

On Linux, use `MRH_INTEGRATION=1 .venv/bin/python -m pytest -q tests`. The tests start their own temporary replica set. NVIDIA responses and the Cloudflare JWKS service are controlled fixtures in integration tests. Actual signature validation and access-token validation execute locally. SMTP tests inspect the encrypted outbox. Missing external CLI engines produce explicit test skips. Check the skip summary before accepting a release.

## Owner acceptance before public launch

- Confirm the intended VPS, free resources, domain, private data tree, container permissions and port availability. Build on the target architecture. Recreate the service containers and verify persisted test records and file ownership.
- Exercise signup, verification, password recovery and owner notifications with the configured Gmail account. Confirm SPF/DKIM settings and actual delivery.
- Verify edge MFA on all admin paths, direct-origin isolation, owner removal, and ordinary login without an Access challenge.
- Upload the actual UPI QR. Review the recipient and price snapshot, approve a real received low-value payment, download the correct receipt and reconcile the subscription expiry.
- Confirm NVIDIA commercial permissions and endpoint limits. Exercise rate limiting and actual model output with consented, non-sensitive documents. Review smart suggestions before approving final outputs.
- Inspect the first scheduled backup, run the isolated restore, and rehearse recovery together with an owner-controlled copy of the private files.
- Review conversion quality on representative documents, fonts, Hindi OCR, signature trust, accessibility, policies and capacity. The target VPS, real bank, live SMTP, live inference and edge MFA need owner-environment verification.

## Existing installations and repeat deployments

Use [CI/CD](CI-CD.md) for the six deployment secrets, private repository setup, protected environments and application rollback. Initial provisioning and changes to Compose or the migration module require a reviewed maintenance operation. For an existing installation adopting this release, prepare the additional Project-2 directories before enabling the new bind mounts. Check their permissions as UID 10001 and run the disposable Linux validation before switching the application. Subsequent compatible releases can use the manual Deploy workflow.

The API reads an optional owner-supplied `brand.png`, `favicon.png` or `toolkit.png` in the read-only Project-2 Branding mount and otherwise serves the bundled asset. The application, access denials and worker events use separate rotating logs below Project-2/Logs. Each stream retains its current 1 MiB file and up to three rotated files. These operational events contain fixed labels and status codes. Detailed owner audit records and hot application settings live in MongoDB. The Mongo keyfile and engine socket use Config. The existing source checkout's private `.env` remains operator-managed and must accompany the [coordinated recovery set](RECOVERY.md).

Run `python deploy/preview.py --smoke` to verify a guest upload and rotation with a disposable loopback installation. Use `python deploy/preview.py` to interact with the UI. For hardware qualification, follow the [worker benchmark procedure](PERFORMANCE.md). Compare real Office latency and queue depth before increasing worker count.
