# Catalog verification matrix

The browser and database evidence below predates the Atlas cutover. The Linux native-document suite runs on the Atlas branch. End-to-end acceptance for accounts, live jobs and recovery uses the dedicated Atlas suite. See the [current verification report](VERIFICATION.md) for its execution status.

All 44 entries below refer to slugs in [the public catalog](../web/catalog.json). The browser test visits each tool as an authenticated user. It checks the upload interface on 43 routes and the builder on the workflow route. The browser performs an actual compression upload and download. The other processing witnesses come from the engine and service tests. Rows describe the strongest output check actually exercised.

For each row the service suite submits through `POST /api/jobs` with a Premium test account, rejects an invalid options shape, enforces a concurrent limit, and denies another session's download. It cancels the job, checks the unavailable download, advances expiry and checks removal of its private directory. The suite also checks each catalog entry's server-side Guest and Free entitlement decision. Daily limits, tool disabling, nested permissions, storage reservations and workflow trials have separate service cases. The tests do not enumerate every plan, malformed file and browser option combination for each tool.

| Catalog route | Access | Browser | Processing and output evidence | External dependency |
| --- | --- | --- | --- | --- |
| `merge-pdf` | Guest / Free / Premium | Tool form | Two three-page inputs produce a six-page PDF. | Local fixture |
| `split-pdf` | Guest / Free / Premium | Tool form | Selected ranges produce a readable archive with multiple entries. | Local fixture |
| `compress-pdf` | Guest / Free / Premium | Tool form | Page count is preserved and the fixture output fits within the original byte size. | Local fixture |
| `remove-pages` | Guest / Free / Premium | Tool form | Removing page 2 leaves two pages. | Local fixture |
| `extract-pages` | Guest / Free / Premium | Tool form | Selecting page 2 yields one page. | Local fixture |
| `organize-pdf` | Guest / Free / Premium | Tool form | Reordered output starts with the text from source page 3. | Local fixture |
| `rotate-pdf` | Guest / Free / Premium | Tool form | Downloaded page has a 90-degree rotation. | Local fixture |
| `jpg-to-pdf` | Guest / Free / Premium | Tool form | Two generated raster images produce two PDF pages. This fixture uses PNG. | Local fixture |
| `pdf-to-jpg` | Guest / Free / Premium | Tool form | Three-page source produces a readable multi-entry image archive. | Local fixture |
| `word-to-pdf` | Guest / Free / Premium | Tool form | Generated DOCX produces one PDF page containing the fixture text. | Local fixture |
| `excel-to-pdf` | Guest / Free / Premium | Tool form | Generated XLSX produces one PDF page containing the fixture text. | Local fixture |
| `powerpoint-to-pdf` | Guest / Free / Premium | Tool form | Generated PPTX produces one PDF page containing the fixture text. | Local fixture |
| `add-watermark` | Guest / Free / Premium | Tool form | Expected watermark text is extractable from the result. | Local fixture |
| `page-numbers` | Guest / Free / Premium | Tool form | Generated PDF reopens with the expected page count. Number placement lacks a visual oracle. | Local fixture |
| `pdf-to-word` | Premium | Tool form | DOCX ZIP integrity and Office content-type manifest checked. | Local fixture |
| `pdf-to-excel` | Premium | Tool form | XLSX ZIP integrity and Office content-type manifest checked. | Local fixture |
| `pdf-to-powerpoint` | Premium | Tool form | PPTX ZIP integrity and Office content-type manifest checked. | Local fixture |
| `html-to-pdf` | Premium | Tool form | Extracted PDF text contains the input HTML paragraph. | Local fixture |
| `pdf-to-pdfa` | Premium | Tool form | Archival output passes the configured veraPDF profile check. | Local fixture |
| `edit-pdf` | Premium | Tool form | Annotation output reopens and replacement text is found in the edited document. | Local fixture |
| `crop-pdf` | Premium | Tool form | Cropped PDF reopens with three pages. Fixture does not compare rendered margins. | Local fixture |
| `repair-pdf` | Premium | Tool form | Repaired fixture reopens with three pages. Recovery on arbitrary corrupt files is unverified. | Local fixture |
| `ocr-pdf` | Premium | Tool form | Tesseract runs and the result reopens with the expected pages. Accuracy on production scans is unmeasured. | Local fixture |
| `scan-to-pdf` | Premium | Tool form | Generated scan produces a single readable PDF page. | Local fixture |
| `pdf-forms` | Premium | Tool form | Create and fill store the expected field value. Flattening removes interactive fields. | Local fixture |
| `protect-pdf` | Premium | Tool form | Output is encrypted and reopening requires credentials. | Local fixture |
| `unlock-pdf` | Premium | Tool form | Incorrect password is rejected and the authorized password opens the three-page result. | Local fixture |
| `sign-pdf` | Premium | Tool form | Visual signing produces a readable three-page PDF. Signature placement lacks a visual oracle. | Local fixture |
| `compare-pdf` | Premium | Tool form | Identical inputs return the expected no-difference text. | Local fixture |
| `ai-pdf-summarizer` | Premium | Tool form | Grounded request and fixture summary response pass through the processing job. | Live NVIDIA pending |
| `ai-pdf-translator` | Premium | Tool form | Grounded request and fixture response exercise the translation path. Linguistic quality needs a live model. | Live NVIDIA pending |
| `ai-chat-with-pdf` | Premium | Tool form | Fixture question and page excerpts reach the approved endpoint contract. | Live NVIDIA pending |
| `ai-data-extraction` | Premium | Tool form | Structured fixture result passes the extraction job. Separate CSV and XLSX tests check cell escaping. | Live NVIDIA pending |
| `pdf-to-markdown` | Premium | Tool form | Markdown includes the third-page heading and its source text. | Local fixture |
| `ai-smart-split` | Premium | Tool form | A fixture section boundary is returned through the split-review job. | Live NVIDIA pending |
| `ai-smart-redaction` | Premium | Tool form | A fixture match is processed against the document text for review. | Live NVIDIA pending |
| `manual-pdf-redaction` | Premium | Tool form | Full-page fixture redaction removes extractable text and blackens sampled pixels. | Local fixture |
| `advanced-ocr` | Premium | Tool form | Tesseract runs with explicit page segmentation. Output page count matches the input. | Local fixture |
| `pdf-to-word-ocr` | Premium | Tool form | OCR produces a readable Office archive with its content-type manifest. | Local fixture |
| `pdf-to-excel-ocr` | Premium | Tool form | OCR produces a readable Office archive with its content-type manifest. | Local fixture |
| `pdf-to-powerpoint-ocr` | Premium | Tool form | OCR produces a readable Office archive with its content-type manifest. | Local fixture |
| `digital-signature` | Premium | Tool form | Fixture certificate signs a PDF and integrity verification runs. Production trust roots need owner configuration. | Owner trust policy |
| `batch-processing` | Premium | Tool form | Two inputs pass through a nested rotation and return a batch ZIP. | Local fixture |
| `automated-workflows` | Free trial / Premium | Builder | Real rotate and crop steps produce a downloadable PDF. Concurrent trials, failure and expiry paths are exercised. | Local fixture |

Fixture validation does not establish production layout fidelity, OCR accuracy across languages or model quality. See [conversion limits](API.md), [local test results](VERIFICATION.md) and [external acceptance](DEPLOYMENT.md).
