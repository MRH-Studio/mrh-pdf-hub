# Dependencies and external services

Primary Python dependency versions used for local verification are recorded in `requirements.txt`. Development tools are in `requirements-dev.txt`. Container rebuilds resolve operating-system packages and transitive dependencies. For a production release, record image digests, the resolved package inventory and release-specific notices alongside the deployment.

| Component | Use and licensing considerations |
| --- | --- |
| FastAPI, Uvicorn, Pydantic, PyMongo and redis-py | HTTP API, transport, validation, database access and queue notifications. Retain the notices shipped with the installed packages. |
| pypdf, pikepdf/qpdf, pypdfium2/PDFium and Pillow | PDF manipulation, repair, rasterization and image validation. PDFium binaries include third-party notices. pikepdf is MPL-2.0. |
| ReportLab, python-docx, python-pptx, openpyxl, pdfplumber | Create and inspect PDF, Office and tabular output. Recovered layout and table structure depend on source content. |
| LibreOffice and Tesseract | Headless Office import and local OCR. The Linux image installs English and Hindi language data and redistributable fonts. Review the notices of the exact distribution. [LibreOffice licenses](https://www.libreoffice.org/about-us/licenses/) |
| veraPDF Greenfield CLI and Java | Validate every generated PDF/A-2b. The build verifies the pinned release archive checksum. Preserve upstream license files and notices when redistributing the engine image. [veraPDF project](https://verapdf.org/home/) |
| pyHanko, cryptography, Argon2 and PyJWT | Certificate signing, offline verification, authenticated encryption, password hashing and Cloudflare JWT validation. |
| MongoDB Community Server and MongoDB Database Tools | Self-hosted replica set and logical backups. Review the Server Side Public License and the Database Tools distribution terms for the intended deployment. [MongoDB licensing](https://www.mongodb.com/legal/licensing/server-side-public-license) |
| Redis 7.4 | Internal queue notifications and persistence. Review the licenses for this exact release before redistributing or offering a hosted service. [Redis licensing](https://redis.io/legal/licenses/) |
| Nginx and cloudflared | Private reverse proxy and optional production Tunnel connector. The Tunnel token, Access issuer and audience belong to the owner. |
| DM Sans | Bundled local Latin variable font. Its SIL Open Font License is included in [the asset notice](../web/assets/DM-Sans-LICENSE.txt). |
| MRHStudio artwork | The logo and central PDF illustration were extracted from the supplied visual reference. The owner should retain the relevant artwork rights for publication. Other controls and icons are rendered as interface elements. |

**Data sent outside the VPS** is limited by configured services. Cloudflare handles proxied traffic and owner authentication. Gmail SMTP receives message recipients and message content, including private verification or recovery links where applicable. NVIDIA receives a consented question or selected document text and an operation-specific instruction. Provider retention and account terms depend on the owner’s arrangements. Application state and uploaded files are stored on the VPS. Cloud imports, cloud backup sync, gateway payments, AutoPay and local model weights are disabled.

No paid conversion engine or automatic paid inference fallback is configured. The product uses a private manual UPI review workflow. It cannot independently confirm bank settlement. Offline PDF signature verification uses configured trust roots and cannot confirm current revocation status through the network.
