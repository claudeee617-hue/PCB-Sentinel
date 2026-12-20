"""Security and extraction tests for P1.6 secure datasheet PDF extraction."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from pcb_sentinel import datasheet
from pcb_sentinel.api import main as api_main
from pcb_sentinel.datasheet import DatasheetRejected, extract_datasheet, extract_uploaded_pdf


def make_pdf(pages: list[list[str]]) -> bytes:
    """Build a tiny valid text PDF (standard Helvetica) for tests without extra tooling."""
    objs: list[str] = []

    def obj(s: str) -> int:
        objs.append(s)
        return len(objs)

    font = obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids: list[int] = []
    content_ids: list[int] = []
    for lines in pages:
        stream = "BT /F1 10 Tf 50 750 Td 14 TL\n" + "\n".join(
            "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*" for ln in lines
        ) + "\nET"
        content_ids.append(obj(f"<< /Length {len(stream.encode())} >>\nstream\n{stream}\nendstream"))
    pages_obj = obj("PLACEHOLDER")
    for ci in content_ids:
        page_ids.append(obj(
            f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font} 0 R >> >> /Contents {ci} 0 R >>"))
    objs[pages_obj - 1] = f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {len(page_ids)} >>"
    catalog = obj(f"<< /Type /Catalog /Pages {pages_obj} 0 R >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, s in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{s}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


@pytest.fixture()
def sample_pdf() -> bytes:
    return make_pdf([
        ["ACME Widget Datasheet", "Manufacturer Part Number: LM358DR", "Package: SOIC-8",
         "1. Absolute Maximum Ratings", "Supply Voltage VCC 7 V", "Operating Temperature -40 to 85 °C"],
        ["Pin Configuration", "1 OUTA Output", "2 INA- Input",
         "Electrical Characteristics", "Input Offset Voltage 2 mV", "Supply Current 1 mA"],
    ])


BOM = [{"refs": ["U1"], "value": "LM358", "footprint": "SOIC-8", "mpn": "LM358DR", "qty": 1, "line": 2}]


def test_extract_returns_page_referenced_candidates_with_warnings(sample_pdf):
    r = extract_datasheet(sample_pdf, "widget.pdf", bom=BOM)
    assert r["schema"] == "pcb-sentinel.datasheet.v1"
    assert r["file"]["pages"] == 2
    assert r["manual_verification_required"] is True and r["verified"] is False
    assert r["manual_verification"] is None
    cats = {x["category"] for x in r["ratings"]}
    assert "absolute_maximum" in cats and "electrical_characteristics" in cats
    absmax = next(x for x in r["ratings"] if x["category"] == "absolute_maximum")
    assert absmax["source_page"] == 1 and absmax["confidence"] == "high"
    assert absmax["manual_verification_required"] is True
    assert any(x["source_page"] == 2 for x in r["ratings"] if x["category"] == "electrical_characteristics")
    assert r["pinout"] and any("OUTA" in p["description"] and p["source_page"] == 2 for p in r["pinout"])
    assert any(p["package"].upper() == "SOIC-8" and p["source_page"] == 1 for p in r["packages"])
    assert any(m["value"] == "LM358DR" and m["source_page"] == 1 for m in r["mpns"])
    match = r["bom_matches"][0]
    assert match["matched"] is True and match["mpn"] == "LM358DR" and match["source_page"] == 1
    assert any("manual verification" in w.lower() for w in r["warnings"])
    assert "passive PDF text only" in r["security"]


def test_unmatched_bom_line_and_missing_fields_warn(sample_pdf):
    bom = [{"refs": ["U9"], "value": "OTHER", "footprint": "SOT-23", "mpn": "XYZ999", "qty": 1}]
    r = extract_datasheet(sample_pdf, "widget.pdf", bom=bom)
    assert r["bom_matches"][0]["matched"] is False
    assert any("No BOM line MPN matched" in w for w in r["warnings"])
    blank = extract_datasheet(make_pdf([["Hello"]]), "scan.pdf")
    assert not blank["ratings"] and not blank["pinout"]
    assert any("No electrical or absolute-maximum ratings" in w for w in blank["warnings"])
    assert any("scanned" in w.lower() or "manual" in w.lower() for w in blank["warnings"])


def test_upload_validation_rejects_unsafe_or_wrong_files(sample_pdf):
    with pytest.raises(DatasheetRejected) as e:
        extract_uploaded_pdf("x.txt", "text/plain", sample_pdf)
    assert e.value.status_code == 415
    with pytest.raises(DatasheetRejected) as e:
        extract_uploaded_pdf("x.pdf", "text/html", sample_pdf)
    assert e.value.status_code == 415
    with pytest.raises(DatasheetRejected) as e:
        extract_uploaded_pdf("x.pdf", "application/pdf", b"not a pdf")
    assert e.value.status_code == 415
    with pytest.raises(DatasheetRejected) as e:
        extract_uploaded_pdf("x.pdf", "application/pdf", sample_pdf[:-8])
    assert e.value.status_code == 400
    active = sample_pdf.replace(b"%%EOF", b"/JavaScript\n%%EOF")
    with pytest.raises(DatasheetRejected) as e:
        extract_uploaded_pdf("x.pdf", "application/pdf", active)
    assert e.value.status_code == 400 and "active" in e.value.reason.lower()
    with pytest.raises(DatasheetRejected) as e:
        extract_uploaded_pdf("x.pdf", "application/pdf", b"")
    assert e.value.status_code == 400


def test_size_and_page_limits(sample_pdf, monkeypatch):
    monkeypatch.setattr(datasheet, "MAX_PDF_BYTES", 100)
    with pytest.raises(DatasheetRejected) as e:
        extract_uploaded_pdf("x.pdf", "application/pdf", sample_pdf)
    assert e.value.status_code == 413
    monkeypatch.setattr(datasheet, "MAX_PDF_BYTES", 10 * 1024 * 1024)
    monkeypatch.setattr(datasheet, "MAX_PAGES", 1)
    with pytest.raises(DatasheetRejected) as e:
        extract_uploaded_pdf("x.pdf", "application/pdf", sample_pdf)
    assert e.value.status_code == 413


@pytest.fixture()
def datasheet_job():
    jid = "J-ds-test"
    api_main.STORE.save_job({
        "id": jid, "project_id": "P-ds", "profile": "Deep", "status": "completed",
        "created_at": "2026-12-20T00:00:00Z", "finished_at": "2026-12-20T00:00:01Z",
        "gate": "HOLD", "gate_reason": "test", "progress": {}, "coverage": {},
        "checks": [], "repair_plan": [], "repair_txns": [], "options": {}, "toolchain": {},
        "ir_summary": {"bom": BOM}, "findings": [],
    })
    yield jid
    api_main.STORE.delete_job(jid)


def test_api_extract_list_verify_and_no_raw_pdf_kept(sample_pdf, datasheet_job):
    client = TestClient(api_main.app)
    r = client.post(f"/api/jobs/{datasheet_job}/datasheets/extract",
                    files={"file": ("widget.pdf", sample_pdf, "application/pdf")})
    assert r.status_code == 200, r.text
    d = r.json()["datasheet"]
    did = d["id"]
    assert d["job_id"] == datasheet_job and d["verified"] is False
    assert d["bom_matches"][0]["matched"] is True
    ddir = api_main.DATA_DIR / "jobs" / datasheet_job / "datasheets"
    files = list(ddir.iterdir())
    assert files and all(p.suffix == ".json" for p in files), "raw PDF bytes must not be stored"

    listed = client.get(f"/api/jobs/{datasheet_job}/datasheets")
    assert listed.status_code == 200 and listed.json()["datasheets"][0]["id"] == did
    got = client.get(f"/api/jobs/{datasheet_job}/datasheets/{did}")
    assert got.status_code == 200 and got.json()["datasheet"]["file"]["name"] == "widget.pdf"

    v = client.post(f"/api/jobs/{datasheet_job}/datasheets/{did}/verify",
                    json={"verified": True, "note": "checked page 1"})
    assert v.status_code == 200
    assert v.json()["datasheet"]["verified"] is True
    assert v.json()["datasheet"]["manual_verification"]["note"] == "checked page 1"
    v2 = client.post(f"/api/jobs/{datasheet_job}/datasheets/{did}/verify", json={"verified": False})
    assert v2.json()["datasheet"]["verified"] is False

    assert client.get(f"/api/jobs/{datasheet_job}/datasheets/DS-../../x").status_code == 404
    assert client.get("/api/jobs/J-missing/datasheets").status_code == 404


def test_api_rejects_bad_upload_with_clear_status(sample_pdf, datasheet_job):
    client = TestClient(api_main.app)
    url = f"/api/jobs/{datasheet_job}/datasheets/extract"
    assert client.post(url, files={"file": ("x.pdf", sample_pdf, "text/plain")}).status_code == 415
    assert client.post(url, files={"file": ("x.exe", sample_pdf, "application/pdf")}).status_code == 415
    assert client.post(url, files={"file": ("x.pdf", b"notpdf", "application/pdf")}).status_code == 415
    assert client.post(url, files={"file": ("x.pdf", b"", "application/pdf")}).status_code == 400
