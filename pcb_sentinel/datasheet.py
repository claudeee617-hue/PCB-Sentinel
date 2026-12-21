"""Secure, local-only PDF datasheet extraction.

The parser treats every uploaded PDF as untrusted data:
* only PDF MIME/extension and a ``%PDF-`` signature are accepted;
* size and page counts are capped;
* encrypted files and files with active/embedded content markers are refused;
* no JavaScript, attachments or actions are executed, and no external service is called;
* only extracted text is kept; the raw uploaded bytes are not stored.

Extraction is heuristic text matching. Every value is marked as requiring manual
verification and carries its source page and confidence. Missing data is reported as a
warning, never filled in from guesses.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
from typing import Any

MAX_PDF_BYTES = int(float(os.environ.get("PCB_SENTINEL_MAX_DATASHEET_MB", "10")) * 1024 * 1024)
MAX_PAGES = int(os.environ.get("PCB_SENTINEL_MAX_DATASHEET_PAGES", "80"))
MAX_TEXT_CHARS = int(os.environ.get("PCB_SENTINEL_MAX_DATASHEET_TEXT", "250000"))
MAX_RATINGS = 80

ALLOWED_MIME = {"application/pdf"}
ACTIVE_MARKERS = (b"/javascript", b"/launch", b"/embeddedfile", b"/richmedia", b"/openaction", b"/xfa")

_SECURITY_NOTE = (
    "Uploaded file is parsed as passive PDF text only. Active content is rejected, "
    "no file is executed, no network or AI service is called, and the raw upload is not kept."
)


class DatasheetRejected(Exception):
    def __init__(self, reason: str, status_code: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code


def validate_upload(filename: str, content_type: str, data: bytes) -> str:
    """Validate metadata and bytes. Returns a safe display filename."""
    name = os.path.basename((filename or "").replace("\\", "/")).strip()
    if not name:
        raise DatasheetRejected("A PDF file is required.", 400)
    if not name.lower().endswith(".pdf"):
        raise DatasheetRejected("Only .pdf uploads are accepted.", 415)
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    if mime not in ALLOWED_MIME:
        raise DatasheetRejected("Only application/pdf content is accepted.", 415)
    if not data:
        raise DatasheetRejected("The PDF file is empty.", 400)
    if len(data) > MAX_PDF_BYTES:
        raise DatasheetRejected(f"PDF is larger than the {MAX_PDF_BYTES // (1024 * 1024)} MB upload limit.", 413)
    if not data.startswith(b"%PDF-"):
        raise DatasheetRejected("File signature is not PDF (%PDF- header missing).", 415)
    if b"%%EOF" not in data[-2048:]:
        raise DatasheetRejected("PDF is incomplete (missing %%EOF marker).", 400)
    low = data.lower()
    for marker in ACTIVE_MARKERS:
        if marker in low:
            raise DatasheetRejected(
                f"PDF contains active or embedded content marker {marker.decode('ascii')}; rejected for safety.", 400)
    return name[:120]


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


_SECTION_PATTERNS = [
    ("absolute_maximum", re.compile(r"^absolute maximum ratings?\b", re.I)),
    ("recommended_operating", re.compile(r"^recommended (?:operating|operation) conditions?\b", re.I)),
    ("electrical_characteristics", re.compile(r"^electrical characteristics?\b", re.I)),
    ("thermal", re.compile(r"^thermal (?:information|characteristics|resistance)\b", re.I)),
    ("operating", re.compile(r"^operating (?:conditions?|ratings?|temperature range)\b", re.I)),
    ("pinout", re.compile(r"^pin(?:out| configuration| descriptions?| functions?| assignments?)\b", re.I)),
    ("package", re.compile(r"^package(?: information| outline| mechanical data| type)?\b", re.I)),
    ("ordering", re.compile(r"^ordering information\b", re.I)),
]
_RATING_SECTIONS = {"absolute_maximum", "recommended_operating", "electrical_characteristics", "thermal", "operating"}

_RATING_RE = re.compile(
    r"(?P<num>[-+]?\d+(?:\.\d+)?)"
    r"(?:\s*(?:to|\.\.|–|—|-)\s*(?P<num2>[-+]?\d+(?:\.\d+)?))?"
    r"\s*(?P<unit>mV|µV|uV|kV|V|µA|uA|nA|mA|A|µW|uW|mW|kW|W|°C|degC|MHz|kHz|GHz|Hz|kΩ|kOhm|MΩ|MOhm|Ω|ohm|pF|nF|µF|uF|mF|F|ns|µs|us|ms|%)(?![A-Za-z])"
)
_FALLBACK_KEYWORDS = re.compile(
    r"\b(absolute maximum|maximum rating|supply voltage|operating voltage|input voltage|"
    r"output current|power dissipation|junction temperature|operating temperature|thermal resistance)\b", re.I)
_PACKAGE_RE = re.compile(
    r"\b(?:SOIC|SSOP|TSSOP|MSOP|QFN|DFN|SOT-?23|SOT-?223|TO-?220|DIP|PDIP|LQFP|TQFP|QFP|BGA|WLCSP|"
    r"SOD-?\d+|SMA|SMB|SMC|0201|0402|0603|0805|1206|2512)[A-Za-z0-9-]*\b", re.I)
_MPN_LABEL_RE = re.compile(
    r"(?:manufacturer\s+part\s+number|manufacturer\s+part\s+no\.?|mfr\.?\s*(?:part\s*)?(?:number|no\.?|#)?|"
    r"part\s+number|mpn|ordering\s+(?:code|part\s+number)|device(?:\s+model)?)"
    r"\s*[:#\-]?\s*([A-Za-z0-9][A-Za-z0-9._/-]{1,40})", re.I)
_MPN_STOP = {"package", "information", "description", "characteristics", "ratings", "ordering", "marking", "type", "name", "outline"}


def _section_for(line: str) -> str:
    # Datasheet headings are often numbered ("1. Absolute Maximum Ratings") or have a trailing note.
    candidate = re.sub(r"^(?:\d+(?:\.\d+)*\.?\s+)", "", line).strip()
    for name, rx in _SECTION_PATTERNS:
        if rx.match(candidate):
            return name
    return ""


def _page_of_pattern(page_texts: list[str], pattern: re.Pattern) -> int | None:
    for i, text in enumerate(page_texts, 1):
        if pattern.search(text):
            return i
    return None


def _mpn_pattern(mpn: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(mpn) + r"(?![A-Za-z0-9])", re.I)


def extract_datasheet(data: bytes, filename: str = "datasheet.pdf", bom: list[dict] | None = None) -> dict[str, Any]:
    """Parse PDF bytes into labelled, page-referenced candidate values (heuristic)."""
    try:
        from pypdf import PdfReader
    except Exception as e:  # dependency missing: report blocked, never pretend
        raise DatasheetRejected(f"BLOCKED: pypdf is not installed ({e}).", 503)
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise DatasheetRejected("Encrypted PDFs are not accepted; decrypt it locally first.", 400)
        pages = list(reader.pages)
    except DatasheetRejected:
        raise
    except Exception as e:
        raise DatasheetRejected(f"PDF could not be opened safely: {type(e).__name__}: {e}", 422)
    if len(pages) == 0:
        raise DatasheetRejected("PDF has no pages.", 422)
    if len(pages) > MAX_PAGES:
        raise DatasheetRejected(f"PDF has {len(pages)} pages; the limit is {MAX_PAGES}.", 413)

    warnings: list[str] = []
    page_texts: list[str] = []
    total_chars = 0
    truncated = False
    for i, page in enumerate(pages, 1):
        try:
            txt = page.extract_text() or ""
        except Exception as e:
            warnings.append(f"Page {i} text extraction failed ({type(e).__name__}); values from this page are missing.")
            txt = ""
        remaining = MAX_TEXT_CHARS - total_chars
        if remaining <= 0:
            truncated = True
            txt = ""
        elif len(txt) > remaining:
            txt = txt[:remaining]
            truncated = True
        total_chars += len(txt)
        page_texts.append(txt)
    if truncated:
        warnings.append(f"Text extraction stopped at the {MAX_TEXT_CHARS} character safety cap.")
    full_text = "\n".join(page_texts)
    if total_chars < 40:
        warnings.append("Very little extractable text found. The PDF may be scanned images; no OCR is performed.")

    # Locate sections and parse candidate ratings with page references.
    section = ""
    ratings: list[dict[str, Any]] = []
    pinout: list[dict[str, Any]] = []
    seen_ratings: set[tuple] = set()
    for page_no, text in enumerate(page_texts, 1):
        for raw in text.splitlines():
            line = _clean(raw)
            if not line:
                continue
            sec = _section_for(line)
            if sec and len(line) <= 90:
                section = sec
                continue
            if section in _RATING_SECTIONS:
                m = _RATING_RE.search(line)
                if m and len(ratings) < MAX_RATINGS:
                    param = line[:m.start()].strip(" :;,-–—.") or line[:80]
                    param = param[:120]
                    value = m.group(0).strip()
                    key = (section, param.lower(), value.lower())
                    if key in seen_ratings:
                        continue
                    seen_ratings.add(key)
                    confidence = "high" if section in ("absolute_maximum", "recommended_operating") and len(param) >= 2 else "medium"
                    ratings.append({
                        "category": section, "parameter": param, "value": value,
                        "source_page": page_no, "evidence": line[:240], "confidence": confidence,
                        "confidence_reason": "explicit ratings section heading and unit-bearing value" if confidence == "high"
                        else "ratings section inferred from surrounding text; verify row binding",
                        "manual_verification_required": True,
                    })
            elif section == "pinout" and len(pinout) < 40:
                if len(line) <= 200:
                    pinout.append({
                        "description": line[:200], "source_page": page_no,
                        "confidence": "medium" if re.search(r"\b\d+\b", line) else "low",
                        "evidence": line[:200], "manual_verification_required": True,
                    })

    # Fallback: no ratings section found, look for explicit rating keywords with units.
    if not ratings:
        for page_no, text in enumerate(page_texts, 1):
            for raw in text.splitlines():
                line = _clean(raw)
                if not line or len(line) > 240 or not _FALLBACK_KEYWORDS.search(line):
                    continue
                m = _RATING_RE.search(line)
                if not m or len(ratings) >= MAX_RATINGS:
                    continue
                param = line[:m.start()].strip(" :;,-–—.") or line[:80]
                key = ("general_rating", param.lower(), m.group(0).lower())
                if key in seen_ratings:
                    continue
                seen_ratings.add(key)
                ratings.append({
                    "category": "general_rating", "parameter": param[:120], "value": m.group(0).strip(),
                    "source_page": page_no, "evidence": line[:240], "confidence": "low",
                    "confidence_reason": "keyword match without a recognised ratings section heading",
                    "manual_verification_required": True,
                })

    # Pinout fallback when no pin section was found.
    if not pinout:
        pin_rx = re.compile(r"\bpin\s*(?:no\.?|number)?\s*\d+\b", re.I)
        for page_no, text in enumerate(page_texts, 1):
            for raw in text.splitlines():
                line = _clean(raw)
                if line and len(line) <= 180 and pin_rx.search(line):
                    pinout.append({
                        "description": line[:180], "source_page": page_no, "confidence": "low",
                        "evidence": line[:180], "manual_verification_required": True,
                    })
                    if len(pinout) >= 30:
                        break
            if len(pinout) >= 30:
                break

    # Packages.
    packages: list[dict[str, Any]] = []
    seen_pkg: set[str] = set()
    for page_no, text in enumerate(page_texts, 1):
        for m in _PACKAGE_RE.finditer(text):
            val = m.group(0).strip()
            key = val.upper()
            if key in seen_pkg:
                continue
            seen_pkg.add(key)
            packages.append({"package": val, "source_page": page_no, "confidence": "medium",
                             "evidence": _clean(text[max(0, m.start() - 60):m.end() + 60])[:180],
                             "manual_verification_required": True})

    # MPNs from labelled fields and from BOM known values found in the text.
    mpns: list[dict[str, Any]] = []
    seen_mpn: set[str] = set()

    def add_mpn(value: str, page: int, confidence: str, reason: str):
        value = value.strip(" .,;:()[]")
        if len(value) < 3 or value.lower() in _MPN_STOP:
            return
        key = value.upper()
        if key in seen_mpn:
            return
        seen_mpn.add(key)
        mpns.append({"value": value, "source_page": page, "confidence": confidence,
                     "confidence_reason": reason, "manual_verification_required": True})

    for page_no, text in enumerate(page_texts, 1):
        for line in text.splitlines():
            clean_line = _clean(line)
            for m in _MPN_LABEL_RE.finditer(clean_line):
                tok = m.group(1).strip(" .,;:()[]")
                if not re.search(r"\d", tok) and "-" not in tok:
                    continue
                add_mpn(tok, page_no, "medium", "labelled part-number field in the document text")

    bom = bom or []
    bom_matches: list[dict[str, Any]] = []
    for line in bom:
        mpn = str(line.get("mpn") or "").strip()
        refs = list(line.get("refs") or [])
        entry = {
            "refs": refs, "value": line.get("value", ""), "footprint": line.get("footprint", ""),
            "mpn": mpn, "matched": False, "source_page": None, "confidence": "high" if mpn else "n/a",
            "reason": "",
        }
        if not mpn:
            entry["reason"] = "BOM line has no MPN; matching not possible."
        else:
            page = _page_of_pattern(page_texts, _mpn_pattern(mpn))
            if page is not None:
                entry.update(matched=True, source_page=page, reason="MPN text found in document (case-insensitive token match).")
                add_mpn(mpn, page, "high", "BOM MPN matched in the document text")
            else:
                entry["reason"] = "MPN not found in extracted text; the PDF may use a different ordering code or be scanned."
        bom_matches.append(entry)

    if not ratings:
        warnings.append("No electrical or absolute-maximum ratings were parsed. Check the PDF manually; values are not guessed.")
    elif not any(r["category"] == "absolute_maximum" for r in ratings):
        warnings.append("No absolute-maximum ratings section was identified; ratings found are not confirmed absolute limits.")
    if not pinout:
        warnings.append("No pinout information was parsed. Check the pin table manually.")
    if not packages:
        warnings.append("No package code was recognised. Check the package drawing manually.")
    if not mpns:
        warnings.append("No MPN was parsed and no BOM MPN matched. Check the ordering information manually.")
    if bom and not any(m["matched"] for m in bom_matches):
        warnings.append("No BOM line MPN matched this PDF; this file may be for a different part.")
    uncertain = sum(1 for r in ratings if r["confidence"] != "high")
    if uncertain:
        warnings.append(f"{uncertain} rating(s) have medium/low confidence and need manual verification.")
    warnings.append("All extracted values are candidates from heuristic text parsing. Verify them against the source pages before design use.")

    return {
        "schema": "pcb-sentinel.datasheet.v1",
        "file": {
            "name": filename, "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "pages": len(page_texts), "text_chars": total_chars,
        },
        "parser": "local pypdf text extraction (no execution, no network, no AI service)",
        "evidence_type": "document_extraction",
        "security": _SECURITY_NOTE,
        "mpns": mpns,
        "ratings": ratings,
        "pinout": pinout,
        "packages": packages,
        "bom_matches": bom_matches,
        "warnings": warnings,
        "manual_verification_required": True,
        "verified": False,
        "manual_verification": None,
        "limitations": [
            "Text extraction only; scanned/image-only datasheets need OCR and are reported as missing.",
            "Table columns may be flattened by PDF extraction; parameter/value binding is heuristic.",
            "No external look-up, no AI inference and no automatic trust of the document.",
        ],
    }


def extract_uploaded_pdf(filename: str, content_type: str, data: bytes, bom: list[dict] | None = None) -> dict[str, Any]:
    safe_name = validate_upload(filename, content_type, data)
    result = extract_datasheet(data, safe_name, bom=bom)
    result["upload_validation"] = {"mime": content_type.split(";", 1)[0].strip().lower(), "signature": "%PDF-",
                                   "max_bytes": MAX_PDF_BYTES, "max_pages": MAX_PAGES}
    return result
