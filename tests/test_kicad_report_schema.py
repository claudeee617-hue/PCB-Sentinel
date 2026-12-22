"""A newer KiCad build with a changed JSON report shape must never yield a false PASS."""
from pcb_sentinel.engine.checks.pcb import native_drc_schema_issue
from pcb_sentinel.engine.checks.schematic import native_erc_schema_issue


def _violation():
    return {"type": "clearance", "description": "Clearance violation", "severity": "error", "items": []}


def test_erc_report_requires_sheet_and_violation_arrays_and_records():
    assert native_erc_schema_issue({"sheets": [{"violations": [_violation()]}]}) == ""
    assert "sheets array" in native_erc_schema_issue({"report": []})
    assert "no sheet records" in native_erc_schema_issue({"sheets": []})
    assert "violations array" in native_erc_schema_issue({"sheets": [{"items": []}]})
    assert "valid severity" in native_erc_schema_issue({"sheets": [{"violations": [{"type": "x", "description": "bad record", "items": []}]}]})


def test_drc_report_requires_all_expected_arrays_and_valid_records():
    current = {
        "violations": [_violation()],
        "unconnected_items": [],
        "schematic_parity": [],
    }
    assert native_drc_schema_issue(current) == ""
    assert "root is not an object" in native_drc_schema_issue([])
    assert "unconnected_items array" in native_drc_schema_issue({
        "violations": [], "schematic_parity": [],
    })
    assert "not a violation object" in native_drc_schema_issue({
        "violations": ["unexpected"], "unconnected_items": [], "schematic_parity": [],
    })
