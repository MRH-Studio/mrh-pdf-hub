# HTTP API and processing contract

The running server publishes its machine-readable specification at `/openapi.json`. All client requests are same-origin. Send `X-MRH-Request: 1` on every mutation. Browser requests with a different Origin are rejected. Sessions use an HTTP-only, SameSite cookie, with Secure enabled for an HTTPS public origin. The frontend never supplies a plan entitlement, a payment amount or an owner ID for its own records.

## Routes

| Action | Endpoint |
| --- | --- |
| Start or inspect guest/user session, plan and limits | `GET /api/session` |
| Directory, tool flags, current prices | `GET /api/tools`, `GET /api/plans` |
| Register, verify, log in/out, forgot/reset | `POST /api/auth/{signup,verify,login,logout,forgot,reset}` |
| Profile, password, deletion | `POST /api/account/{profile,password,delete}` |
| Job submission | `POST /api/jobs` as multipart with `tool`, `options` JSON string and one or more `files` fields |
| Status, SSE, download, cancellation | `GET /api/jobs/{id}`, `GET …/events`, `GET …/download`, `POST …/cancel` |
| Saved workflows | `GET/POST /api/workflows`, `PUT/DELETE /api/workflows/{id}` |
| Profile activity | `GET /api/dashboard` |
| Create or read an order | `POST /api/orders` with `{"plan":"monthly"}` or `yearly`, `GET /api/orders/{id}` |
| Frozen payment QR, proof, receipt | `GET …/qr`, `POST …/proof` with `screenshot` and `utr`, `GET …/receipt` |
| Help and tickets | `POST /api/help/chat`, `GET/POST /api/tickets`, `POST /api/tickets/{id}/reply`, `GET/POST …/attachment` |
| Owner configuration | `GET/PUT /api/admin/settings`, `PUT /api/admin/tools/{slug}`, `POST /api/admin/payment-qr`, `PUT /api/admin/nvidia-credential` |
| Owner reviews | `POST /api/admin/orders/{id}/review`, `GET …/proof`, `GET /api/admin/payments.csv` |
| Owner user/support actions | `POST /api/admin/users/{id}`, `POST /api/admin/tickets/{id}/reply` |
| Reporting | `GET /api/admin/overview`, `GET /api/admin/records/{kind}?q=...` |
| Health | `/health/live`, `/health/ready` |

A job returns HTTP 202 and its ID. Its states are uploading, queued, running, done, failed, and cancelled. Reports include input/output byte counts, current node where available, and the result filename. Expired downloads return 410. Owners and other users receive the same missing-record response for an inaccessible user job. Admin policies also apply when a caller submits a direct request or nests an operation in a workflow.

Public HTML routes include the homepage, `/tools` and `/tools/{slug}`, categories, `/get-started`, `/premium` and policy pages. Private routes include account, checkout, payment status, workflow builder, help and job status. Both `/admin` and `/admin/login` require an edge assertion validated at the origin. The edge handles the identity challenge. Admin APIs independently check the signed assertion, owner allowlist and provisioned Super Admin role.

The owner console sends the settings revision from the GET response in the `If-Match` header on save. A stale revision returns HTTP 409. Reload the settings before retrying. API clients may omit this header for an unconditional save.

The NVIDIA credential endpoint accepts `{"key":"…"}` over the authenticated owner connection. The application encrypts the key with `DATA_KEY`. A saved key takes precedence over `NVIDIA_API_KEY`. Settings report only `nvidia_key_configured`, and the audit records the replacement event.

## Document inputs and results

| Operation family | Inputs and configuration | Result or limitation |
| --- | --- | --- |
| Merge, split, extract, remove, organize | One-based `pages` such as `3,1,4-6`. Merge uses upload order. | PDF or ZIP of split PDFs. A comma delimits split groups. Selected ranges must exist. |
| Rotate, crop | Selected pages, `angle` 90/180/270, or symmetric `margin` in points | Rotation or crop box. A crop changes visible bounds and must never be used for redaction. |
| Compress | `level` low/medium/high/maximum, optional `target_kb` | Repackages streams and optionally re-encodes eligible images. Keeps the smaller result. Tiny or already-optimized PDFs can have zero reduction. |
| Image conversion | JPG/PNG/WebP to PDF, or a PDF to a ZIP of JPEG pages | Image input is decoded and checked before processing. No automatic platform watermark. |
| Office import | DOCX, XLSX or PPTX | Headless LibreOffice generates the PDF. Modern Office formats are supported. Embedded objects, macros and externally loaded assets are restricted. Font substitution and pagination can vary. |
| Word and Excel export | Text PDF, or a separate OCR export for scans | Word reflows text, recovered tables and images. Excel creates sheets from tables or text rows. Complex layouts and formulas require review. |
| PowerPoint export | PDF or OCR variant | Standard export preserves appearance as slide images. OCR export produces editable slide text. |
| HTML to PDF | Local UTF-8 HTML | Renders common headings, body text, lists and table-row text. Scripts, external fetching and full browser CSS layout are excluded. |
| PDF/A | PDF to PDF/A-2b | Renders each page into an image, embeds an sRGB profile and writes identification metadata. veraPDF must confirm conformance. The flattened result loses selectable text, interactive fields and signatures. |
| Overlay editing | `pages`, `text`, `x`, `y`, `size`. A second file supplies an image. Shapes take `width/height`, drawings take coordinate pairs. | Coordinates start at the lower left. Supports annotation comments. Existing text replacement is limited to matching simple Latin text runs using supported fonts. |
| Watermark, page numbers, visual signature | Text or image, page selection, number format with `{page}` and `{total}` | Only the requested overlay is applied. A typed or image signature is visual. |
| PDF Forms | `fields` maps exact form field names to values | Creates, fills and flattens conventional text AcroForm fields. Use mode, page and bottom-left coordinates for placement. XFA/JavaScript-driven forms require a different engine. |
| Repair, protect, unlock | Recoverable PDF, AES password or authorized unlock with valid password | Repair depends on recoverable structure. Existing signatures may be invalidated by a transformation. |
| OCR and scans | English, Hindi or both using `eng`, `hin` or `eng+hin`, supported page segmentation modes | Searchable PDF or an editable Office export. Accuracy depends on scan quality and installed language packs. |
| Compare | Two PDFs | Unified text diff. Image-only differences require visual review. |
| Manual redaction | `confirmed: true` and regions such as `{"page":1,"rect":[0.1,0.1,0.4,0.08]}` | Coordinates are normalized from the top left. Pages are reconstructed from redacted pixels. Original text, objects, metadata and annotations are discarded. |
| Digital signature | PDF plus PKCS#12 certificate and passphrase, or `mode: verify` | Produces a signed PDF or an offline verification report. Integrity, cryptographic validity and certificate trust are distinct fields. Configure an approved trust bundle for trusted verdicts. Online revocation and qualified-signature certification are outside this implementation. |

## NVIDIA, batch and workflows

The summarizer, translator, document chat and extraction tools send selected page text after explicit consent. Excerpts are bounded to 10,000 characters per page and 18,000 characters per request. Chat ranks pages by query-term overlap. The result identifies the pages used. Longer documents can need smaller input sections. Extraction exports JSON, CSV or XLSX. Markdown conversion is local and retains page headings.

Smart Split returns candidate section starts. Smart Redaction matches model-suggested passages against local word coordinates. Users review and select suggestions before creating a split or permanently redacted document. Detection quality depends on the extracted text. Image-only pages need OCR first. The provider cannot call tools or change application state.

Batch Processing accepts `{"operation":"rotate-pdf","options":{"angle":90}}` and a set of PDFs, then returns a ZIP. The visual workflow builder supports a linear, reorderable list of 1–10 compatible nodes. Merge accepts multiple inputs only in the first position. Protect must be last. Conversion to a non-PDF output, arbitrary code, branching and cycles are excluded from these chains. Node settings can be edited in place. Workflow passwords are supplied at execution time. Successful registered Free trials can use eligible Premium nodes while standalone Premium calls remain protected.

## Data model

MongoDB is authoritative. Application records use random 128-bit hexadecimal string identifiers and store references in the same representation. This differs from native BSON ObjectId references in the suggested schema. File fields store only generated relative paths. The storage resolver confines paths to the private root.

| Records | Invariants |
| --- | --- |
| `users`, `sessions`, `tokens`, `roles`, `admin_users` | Unique normalized email. Argon2id password hashes. Hashed expiring tokens are consumed once. Session version changes revoke old credentials. No public admin password. |
| `settings`, `tools`, `migrations`, `audit` | First-run defaults, recorded migration versions, validated owner edits, tool overrides and before/after pricing history. |
| `orders`, `subscriptions`, `refunds` | Frozen server-side prices and payment details, unique sparse UTR, one subscription record per approved order ID. |
| `jobs`, `meters`, `usage`, `workflows` | Transactional active-slot and byte reservations, daily counters, user-specific workflow trial holds, status and execution history. |
| `outbox`, `tickets`, `chats`, `ai_events`, `health`, `rates` | Encrypted queued email bodies, delivery attempts, authenticated support history, provider-reported token counts, worker heartbeat and expiring rate buckets. |

The processing worker releases held trials on failure, cancellation and recovery of interrupted jobs. Monetary values use integer paise. Payment approval and entitlement updates share a transaction. Submitted screenshots have no effect on the subscription until verification.
