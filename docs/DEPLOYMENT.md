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

Production and the disposable Linux stack use `compose.low-memory.yaml` over the base Compose file. The scheduler and engine each allow one document job. The API uses one process. A 96 MiB scratch filesystem, capped native threads and one collection at a time for database tools bound conversion and backup pressure. Large documents can reach the engine limit. Keep the isolated engine and OOM checks enabled.

The preflight budgets the engine's full 320 MiB plus the other concurrent services' 352 MiB reservations and 96 MiB host headroom. It requires 768 MiB of available physical RAM if swap covers the bounded bursts, or the sum of runtime hard caps plus host headroom otherwise. It excludes the one-shot migration from steady state. High memory pressure (10-second Linux PSI at least 5% some or 1% full) blocks admission. For a read-only check run `python3 -m deploy.preflight` from the checked-out release as the deployment account. It reports missing setting names and the measured physical shortfall. After addressing a blocker rerun Deploy on main.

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
| `MONGO_URI` | In Atlas choose Database Access, create a database user, then Connect / Drivers / Python. Use the SRV address, percent-encode credentials, and specify the application database (default `mrh_pdf_hub`). Grant readWrite and dbAdmin only on that database for migrations, validators and indexes. Atlas must support transactions and collMod. Test the selected plan before cutover. |
| `REDIS_PASSWORD` | Generated locally. Coordinate rotation with the Docker Redis service. |
| `ADMIN_EMAILS`, `CF_ACCESS_ISSUER`, `CF_ACCESS_AUDIENCE` | Supply the exact owner email allowlist, team issuer URL and Access application audience. Rerun the migration after adding an owner. |
| `TUNNEL_TOKEN`, `TRUST_TUNNEL_CLIENT_IP` | Use the owner’s Cloudflare Tunnel token with ingress to `http://proxy:8080`. Set the trust flag to `1` only on the private Tunnel deployment. |
| `SMTP_USER`, `SMTP_PASSWORD`, `OWNER_EMAIL` | Configure the Gmail sender, Google App Password and monitored owner inbox. Delivery uses STARTTLS on port 587. The app queues messages, retries up to four attempts and logs delivery state. [Google App Passwords](https://support.google.com/accounts/answer/185833) |
| `NVIDIA_API_KEY`, `NVIDIA_BASE_URL` | Supply an approved hosted NVIDIA endpoint and key. Configure the exact model, budgets and availability in AI Management after confirming terms and quota. [NVIDIA model catalog](https://build.nvidia.com/models) |
| Signature trust | Mount an owner-approved PEM trust bundle read-only in the engine container and set `SIGNATURE_TRUST_BUNDLE` to its in-container path. A certificate can be intact and cryptographically valid while remaining untrusted. |

For Linux local development, leave the Tunnel profile disabled, use `PUBLIC_ORIGIN=http://127.0.0.1:8000` and run `docker compose -f compose.yaml -f compose.local.yaml up -d --build`. This overlay exposes only the reverse proxy on loopback. It uses the same absolute Project-2 bind mounts. Choose a development host or the disposable preview for separate data.

## Validate the Linux stack in isolation

Use a separate Atlas project or cluster for testing. Create a dedicated account with readWrite and dbAdmin on just `mrh_ci_suite`, `mrh_ci_suite_restore`, `mrh_ci_stack`, `mrh_ci_stack_restore` and `mrh_ci_preview`. Select `/mrh_ci` in `ATLAS_TEST_URI` or use the Atlas Drivers URI with an empty database path, which defaults to the same test base. The test harness derives these five database names, leases an empty namespace and cleans up only the database it leased. It refuses occupied namespaces. A crashed run may leave an occupied test database for operator inspection. A separate base such as `mrh_ci_team2` can be used with matching grants.

Set `ATLAS_TEST_URI` through a secret manager. Run `sudo --preserve-env=ATLAS_TEST_URI .venv/bin/python deploy/validate_stack.py` on a disposable Linux Docker host. Its proxy port, Redis, files, backups and Compose project are isolated. CI uses the same command. Restrict Atlas network access to the approved runner egress. Use a runner with controlled egress if the hosted runner network cannot be safely allowlisted.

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

- In Atlas, create a database user scoped to the intended database and cluster. Use Connect, Drivers, Python to copy the SRV template. Store the production URI only on the VPS and a different test URI only in the approved test environment. Allowlist their respective egress IPs. [Atlas database users](https://www.mongodb.com/docs/atlas/security-add-mongodb-users/)
- Enable two-step verification for the Gmail sender and generate an App Password if the account permits it. Use the sender as SMTP_USER and a monitored mailbox as OWNER_EMAIL. [Google App Passwords](https://support.google.com/accounts/answer/185833)
- In Cloudflare Zero Trust, create the remotely managed Tunnel and copy its connector token. From the Access application copy its audience and team issuer. Put only approved owner addresses in ADMIN_EMAILS. [Tunnel tokens](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/remote-tunnel-permissions/) and [Access assertions](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/)
- Sign in to the NVIDIA API catalog, select the approved model and generate its API key. Check quota before enabling inference. [NVIDIA API catalog](https://build.nvidia.com/)
- The owner supplies the UPI recipient details and QR in the admin dashboard.
