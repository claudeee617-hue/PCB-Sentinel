# Secure datasheet PDF extraction (P1.6)

PCB Sentinel extracts **candidate values** from a datasheet PDF with local text parsing.
It never executes the upload, never stores the raw PDF, and never calls an external or AI
service. Extracted values are not trusted facts: every value carries a source page, a
confidence level and `manual_verification_required: true`.

## API

All endpoints need the same auth/Host/Origin guard as the rest of `/api`.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/jobs/{jid}/datasheets/extract` | Multipart upload field `file` (`.pdf`, `application/pdf`). Returns `{"datasheet": {...}}`. |
| `GET` | `/api/jobs/{jid}/datasheets` | List saved extraction results for a job. |
| `GET` | `/api/jobs/{jid}/datasheets/{did}` | Read one extraction result. |
| `POST` | `/api/jobs/{jid}/datasheets/{did}/verify` | Body `{"verified": true/false, "note": "..."}`. Records manual verification; it does not change extracted values. |

Upload extraction is rate limited by `PCB_SENTINEL_MAX_DATASHEET_UPLOADS_PER_HOUR` (default 60).

## Upload validation

- File name must end with `.pdf` (otherwise `415`).
- MIME type must be `application/pdf` (otherwise `415`).
- Bytes must start with `%PDF-` and end with `%%EOF` in the last 2048 bytes (otherwise `415`/`400`).
- Empty files are rejected (`400`).
- Default maximum size is 10 MB (`PCB_SENTINEL_MAX_DATASHEET_MB`); larger files return `413`.
- Default page limit is 80 (`PCB_SENTINEL_MAX_DATASHEET_PAGES`); larger files return `413`.
- Encrypted PDFs are rejected (`400`).
- PDFs containing active/embedded content markers (`/JavaScript`, `/Launch`, `/EmbeddedFile`, `/RichMedia`, `/OpenAction`, `/XFA`) are rejected (`400`).
- Only `pypdf` text extraction runs, inside a worker thread. No subprocess, JavaScript, macro, attachment or action is executed.
- Only the extraction JSON is stored under `<data>/jobs/<jid>/datasheets/DS-*.json`; raw PDF bytes are discarded.

## Extracted data

- `mpns`: labelled part-number candidates plus BOM MPNs found in the text, with page and confidence.
- `bom_matches`: each BOM line with MPN is checked by case-insensitive token match; `matched` is true only when the MPN text is present. Missing MPNs and unmatched PDFs produce warnings.
- `ratings`: candidate values from `Absolute Maximum Ratings`, `Recommended Operating Conditions`, `Electrical Characteristics`, thermal/operating sections (or a low-confidence keyword fallback). Each has category, parameter, value, page, evidence quote and confidence.
- `pinout`: candidate pin descriptions from a pin section (or low-confidence `Pin N` fallback).
- `packages`: recognised package codes with the page where they appear.
- `warnings`: missing sections, scanned/no-text PDFs, low confidence rows, unmatched BOM lines and the manual verification reminder.
- `security`: states the passive parsing rule; `limitations`: states that table binding is heuristic and no OCR is done.

## Manual verification flow

1. Upload the PDF on the **Datasheet PDF** dashboard view (or call the extract endpoint).
2. Compare each candidate with the shown source page; the confidence badge is a parsing hint, not a guarantee.
3. Add a note and press **Mark manually verified** (or **Clear verification**). This stores a timestamp and note, and sets `verified` true/false on the saved result.
4. Never use an unverified or low-confidence value as a design limit without checking the original document.

## Limitations

- Image-only/scanned PDFs have no text; OCR is not implemented and is reported as missing.
- PDF table extraction flattens cells; the parameter/value split is a regex heuristic.
- BOM matching uses exact MPN text; alternate ordering codes are not inferred.
- No external datasheet lookup, AI inference or automatic verification is performed.
