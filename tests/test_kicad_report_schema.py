"""A newer KiCad build with a changed JSON report shape must never yield a false PASS."""
from pcb_sentinel.engine.checks.pcb import native_drc_schema_issue
from pcb_sentinel.engine.checks.schematic import native_erc_schema_issue


def test_erc_report_requires_sheet_and_violation_arrays():
    assert native_erc_schema_issue({"sheets": [{"violations": []}]}) == ""
    assert "sheets array" in native_erc_schema_issue({"report": []})
    assert "no sheet records" in native_erc_schema_issue({"sheets": []})
    assert "violations array" in native_erc_schema_issue({"sheets": [{"items": []}]})


def test_drc_report_requires_all_expected_arrays():
    current = {
        "violations": [],
        "unconnected_items": [],
        "schematic_parity": [],
    }
    assert native_drc_schema_issue(current) == ""
    assert "root is not an object" in native_drc_schema_issue([])
    assert "unconnected_items array" in native_drc_schema_issue({
        "violations": [], "schematic_parity": [],
    })
