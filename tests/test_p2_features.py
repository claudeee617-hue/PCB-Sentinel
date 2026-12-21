"""P2 features: revision compare, CI gate, Ask Sentinel, adapters, project management."""
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcb_sentinel.engine import adapters, assistant, ci_gate, compare, projects_admin
from pcb_sentinel.store import Store


def F(id, check, title, state="FAIL", sev="ERROR", refs=None, **kw):
    return dict(id=id, check_id=check, title=title, state=state, severity=sev, refs=refs or {}, **kw)


def job(id, gate, findings, checks=None, cov=None):
    return {"id": id, "gate": gate, "profile": "Deep", "coverage": cov or {},
            "checks": checks or [{"check_id": "c1", "name": "C1", "state": "FAIL", "findings": findings}]}


# ---- P2.2
def test_compare_new_resolved_worsened_and_gate():
    a = job("A", "REVIEW REQUIRED", [
        F("F-aaaa01", "c1", "Track width 0.15 mm too small", "WARNING", "WARNING", {"net": "VCC"}, observed=0.15, expected=0.25),
        F("F-aaaa02", "c1", "Open net FILT", refs={"net": "FILT"}),
    ], cov={"rule_coverage": 0.8})
    b = job("B", "HOLD", [
        F("F-bbbb01", "c1", "Track width 0.1 mm too small", "FAIL", "ERROR", {"net": "VCC"}, observed=0.1, expected=0.25),
        F("F-bbbb03", "c1", "Unconnected pin", refs={"ref": "R6", "pin": "2"}),
    ], cov={"rule_coverage": 0.9})
    r = compare.compare_runs(a, b)
    assert r["gate_transition"]["direction"] == "worse" and r["regression"]
    assert [x["title"] for x in r["new_findings"]] == ["Unconnected pin"]
    assert [x["title"] for x in r["resolved_findings"]] == ["Open net FILT"]
    assert len(r["worsened_findings"]) == 1      # matched despite changed numbers in title and random ids
    assert r["coverage_change"]["rule_coverage"]["delta"] == 0.1


def test_compare_identical_runs_no_regression_and_missing_inputs():
    a = job("A", "HOLD", [F("F-1", "c1", "x", refs={"net": "N"})])
    assert not compare.compare_runs(a, json.loads(json.dumps(a)))["regression"]
    b = json.loads(json.dumps(a))
    b["checks"].append({"check_id": "sim", "name": "Sim", "state": "BLOCKED", "findings": []})
    a["checks"].append({"check_id": "sim", "name": "Sim", "state": "PASS", "findings": []})
    assert compare.compare_runs(a, b)["newly_missing_inputs"] == ["sim"]


# ---- P2.3
def test_ci_gate_thresholds():
    assert ci_gate.evaluate("HOLD", "hold")["exit_code"] == 2
    assert ci_gate.evaluate("REVIEW REQUIRED", "hold")["passed"]
    assert not ci_gate.evaluate("REVIEW REQUIRED", "review")["passed"]
    assert ci_gate.evaluate("SOFTWARE CHECKS PASSED", "review")["passed"]
    assert ci_gate.evaluate("HOLD", "never")["passed"]
    assert not ci_gate.evaluate("", "review")["passed"]   # unknown gate is never a pass
    with pytest.raises(ValueError):
        ci_gate.evaluate("HOLD", "bogus")


def test_cli_verify_ci_and_compare(sample_zip, tmp_path, no_external_tools, capsys):
    from pcb_sentinel.cli import main
    out1 = tmp_path / "o1"
    assert main(["verify", str(sample_zip), "--profile", "Deep", "--out", str(out1)]) == 2          # HOLD, as before
    assert (out1 / "ci_summary.md").exists()
    assert main(["verify", str(sample_zip), "--profile", "Deep", "--out", str(tmp_path / "o2"), "--fail-on", "never"]) == 0
    out3 = tmp_path / "o3"
    rc = main(["verify", str(sample_zip), "--profile", "Deep", "--out", str(out3), "--fail-on", "never",
               "--baseline", str(out1 / "report" / "report.json"), "--fail-on-regression"])
    assert rc == 0                                                                    # same design: no regression
    cmp_ = json.loads((out3 / "compare.json").read_text())
    assert cmp_["summary"]["new"] == 0 and cmp_["summary"]["worsened"] == 0
    assert main(["compare", str(out1 / "report" / "report.json"), str(out3 / "report" / "report.json"), "--fail-on-regression"]) == 0


# ---- P2.1
@pytest.fixture()
def jb():
    return job("J", "HOLD", [
        F("F-1a2b3c4d", "c1", "Unconnected pin R6.2", refs={"ref": "R6", "pin": "2"}, explanation="pin floats",
          suggested_fix="connect it", confidence="high", evidence="netlist", evidence_type="static_geometry"),
        F("F-5e6f7a8b", "c1", "Clearance violation", "FAIL", "CRITICAL", {"net": "A"}),
        F("F-9c9c9c9c", "c1", "Minor silk", "WARNING", "WARNING"),
    ], checks=[{"check_id": "c1", "name": "C1", "state": "FAIL", "findings": []},
               {"check_id": "native_drc", "name": "DRC", "state": "BLOCKED", "message": "kicad-cli missing", "findings": []}])


def _fill(j):  # findings live inside checks
    j["checks"][0]["findings"] = [F("F-1a2b3c4d", "c1", "Unconnected pin R6.2", refs={"ref": "R6", "pin": "2"}, suggested_fix="connect it"),
                                  F("F-5e6f7a8b", "c1", "Clearance violation", "FAIL", "CRITICAL", {"net": "A"}),
                                  F("F-9c9c9c9c", "c1", "Minor silk", "WARNING", "WARNING")]
    return j


def test_assistant_off_by_default(monkeypatch, jb):
    monkeypatch.delenv("PCB_SENTINEL_ASSISTANT", raising=False)
    assert assistant.status()["enabled"] is False
    with pytest.raises(PermissionError):
        assistant.ask(jb, "why hold?")


def test_assistant_local_grounded_and_readonly(monkeypatch, jb):
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT", "local")
    jb = _fill(jb)
    before = json.dumps(jb, sort_keys=True)
    r = assistant.ask(jb, "Why is this HOLD?")
    assert "F-5e6f7a8b" in r["references"] and "HOLD" in r["answer"]
    assert assistant.ask(jb, "Which nets are disconnected?")["references"] == ["F-1a2b3c4d"]
    assert "native_drc" in assistant.ask(jb, "What evidence is missing?")["answer"]
    assert assistant.ask(jb, "first three fixes")["references"][0] == "F-5e6f7a8b"      # CRITICAL first
    assert "No finding" in assistant.ask(jb, "Explain F-deadbeef01")["answer"]
    assert json.dumps(jb, sort_keys=True) == before and all("disclaimer" in assistant.ask(jb, "summary") for _ in [0])


def test_assistant_cloud_needs_consent_key_and_filters_refs(monkeypatch, jb):
    jb = _fill(jb)
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT", "cloud")
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", "127.0.0.1")
    with pytest.raises(PermissionError):
        assistant.ask(jb, "q")                       # no consent
    monkeypatch.delenv("PCB_SENTINEL_ASSISTANT_API_KEY", raising=False)
    with pytest.raises(ValueError):
        assistant.ask(jb, "q", consent_cloud=True)   # no key/model
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_API_KEY", "k")
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_MODEL", "m")
    sent = {}

    def fake(url, headers, payload):
        sent.update(payload)
        return {"content": [{"type": "text", "text": "See F-1a2b3c4d and invented F-ffffffff."}]}
    r = assistant.ask(jb, "q", consent_cloud=True, transport=fake)
    assert r["references"] == ["F-1a2b3c4d"] and r["source"] == "cloud"       # invented id dropped
    body = sent["messages"][0]["content"]
    assert "Unconnected pin" in body and "k" != sent.get("x-api-key")           # finding text only
    assert "source_dir" not in body


# ---- P2.5
def test_adapters_are_honest():
    reg = {a["id"]: a for a in adapters.adapter_registry({}, {})}
    assert reg["dc_drop"]["state"].startswith("BLOCKED") and reg["thermal"]["status"] == "implemented"
    assert reg["thermal"]["state"].startswith("BLOCKED") and reg["si_pi"]["status"] == "implemented"
    assert reg["rf"]["status"] == "implemented" and reg["em_solver"]["status"] == "planned"
    assert reg["emc"]["status"] == "not_supported" and reg["spice_schematic"]["state"].startswith("BLOCKED")
    reg2 = {a["id"]: a for a in adapters.adapter_registry({"net_currents": {"VCC": 1}}, {"ngspice": {"available": True}})}
    assert reg2["dc_drop"]["state"] == "READY" and reg2["spice_schematic"]["state"] == "READY"


# ---- P2.4
def _seed(tmp_path, n=4):
    st = Store(tmp_path / "d")
    st.save_project({"id": "P-1", "name": "Board", "created_at": "t", "status": "ready", "manifest": []})
    for i in range(n):
        jid = f"J-{i}"
        st.save_job({"id": jid, "project_id": "P-1", "status": "completed", "gate": "HOLD", "created_at": "2026-01-01T00:00:00Z",
                     "checks": [], "options": {"api_key": "SECRET", "net_currents": {"V": 1}}})
        (tmp_path / "d" / "jobs" / jid / "report").mkdir(parents=True)
        (tmp_path / "d" / "jobs" / jid / "report" / "report.json").write_text("{}")
    st.save_job({"id": "J-run", "project_id": "P-1", "status": "running", "created_at": "2026-01-01T00:00:00Z"})
    return st


def test_cleanup_dry_run_retention_and_safety(tmp_path):
    st = _seed(tmp_path)
    res = projects_admin.cleanup(st, tmp_path / "d", keep_last=2)
    assert res["dry_run"] and res["count"] == 2 and st.get_job("J-0")        # nothing deleted on dry run
    assert "J-run" not in res["runs"]                                        # running jobs never candidates
    res = projects_admin.cleanup(st, tmp_path / "d", keep_last=2, dry_run=False)
    assert st.get_job("J-0") is None and not (tmp_path / "d" / "jobs" / "J-0").exists() and st.get_job("J-3")
    assert projects_admin.cleanup(st, tmp_path / "d", keep_last=10, max_age_days=30, dry_run=False)["count"] == 2  # age-based


def test_support_bundle_scrubs_and_excludes_source(tmp_path):
    st = _seed(tmp_path)
    src = tmp_path / "d" / "projects" / "P-1" / "source"
    src.mkdir(parents=True)
    (src / "secret_design.kicad_pcb").write_text("PRIVATE")
    out = projects_admin.build_support_bundle(st, tmp_path / "d", "P-1", ["J-1"], tmp_path / "s.zip", {"api_token": "x"})
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert "runs/J-1/job.json" in names and not any("kicad_pcb" in n for n in names)
        blob = z.read("runs/J-1/job.json").decode() + z.read("support_info.json").decode()
    assert "SECRET" not in blob and '"x"' not in blob and "[REDACTED]" in blob
    with pytest.raises(ValueError):
        projects_admin.build_support_bundle(st, tmp_path / "d", "P-1", [], tmp_path / "e.zip")
    with pytest.raises(ValueError):
        projects_admin.safe_id("../etc")


def test_delete_project_and_rename_and_export(tmp_path):
    st = _seed(tmp_path, 2)
    assert projects_admin.rename_project(st, "P-1", " New name ")["name"] == "New name"
    with pytest.raises(ValueError):
        projects_admin.rename_project(st, "P-1", "")
    ex = projects_admin.export_history(st, "P-1")
    assert len(ex["runs"]) == 3 and ex["project"]["name"] == "New name"
    projects_admin.delete_project(st, tmp_path / "d", "P-1")
    assert st.get_project("P-1") is None and st.list_jobs("P-1") == []


# ---- API
def test_api_p2_routes(sample_zip, monkeypatch, no_external_tools):
    import time
    from pcb_sentinel.api import main as api
    monkeypatch.delenv("PCB_SENTINEL_ASSISTANT", raising=False)
    c = TestClient(api.app)
    with open(sample_zip, "rb") as fh:
        pid = c.post("/api/projects/import", files={"file": ("DemoBoard.zip", fh, "application/zip")}).json()["project"]["id"]
    ids = []
    for _ in range(2):
        jid = c.post(f"/api/projects/{pid}/jobs", json={"profile": "Deep"}).json()["job_id"]
        for _ in range(200):
            if c.get(f"/api/jobs/{jid}").json()["job"]["status"] == "completed":
                break
            time.sleep(0.1)
        ids.append(jid)
    cmp_ = c.get("/api/compare", params={"a": ids[0], "b": ids[1]}).json()
    assert cmp_["summary"]["new"] == 0 and not cmp_["regression"]
    assert c.get("/api/compare", params={"a": "nope", "b": ids[1]}).status_code == 404
    assert c.get("/api/assistant/status").json()["enabled"] is False
    assert c.post(f"/api/jobs/{ids[0]}/assistant", json={"question": "why hold?"}).status_code == 403
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT", "local")
    r = c.post(f"/api/jobs/{ids[0]}/assistant", json={"question": "Why is this HOLD?"})
    assert r.status_code == 200 and r.json()["references"]
    ad = {a["id"]: a for a in c.get(f"/api/jobs/{ids[0]}/adapters").json()["adapters"]}
    assert ad["thermal"]["status"] == "implemented" and ad["emc"]["status"] == "not_supported"
    assert c.post(f"/api/projects/{pid}/rename", json={"name": "Renamed"}).json()["project"]["name"] == "Renamed"
    assert len(c.get(f"/api/projects/{pid}/history/export").json()["runs"]) == 2
    assert c.get(f"/api/projects/{pid}").json()["project"]["last_opened_at"]
    assert c.post("/api/maintenance/cleanup", json={"keep_last": 1}).json()["dry_run"] is True
    sb = c.post(f"/api/projects/{pid}/support-bundle", json={"job_ids": [ids[0]]})
    assert sb.status_code == 200 and sb.content[:2] == b"PK"
    assert c.post(f"/api/projects/{pid}/support-bundle", json={"job_ids": []}).status_code == 400
    assert c.delete(f"/api/jobs/{ids[1]}").status_code == 200 and c.get(f"/api/jobs/{ids[1]}").status_code == 404
    assert c.delete(f"/api/projects/{pid}").json()["deleted_runs"] == 1
    assert c.delete("/api/projects/bad.id").status_code == 400 and c.delete("/api/projects/P-none").status_code == 404


# ---- cost protection (owner's API key must not be spendable by strangers)
def test_cloud_refused_on_non_loopback_host_and_hourly_cap(monkeypatch, jb):
    jb = _fill(jb)
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT", "cloud")
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_API_KEY", "k")
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_MODEL", "m")
    calls = []

    def fake(url, headers, payload):
        calls.append(1)
        return {"content": [{"type": "text", "text": "ok"}]}
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", "0.0.0.0")
    assert "disabled" in assistant.status()["cloud_blocked_reason"]
    with pytest.raises(PermissionError):
        assistant.ask(jb, "q", consent_cloud=True, transport=fake)
    assert calls == []                                   # provider never contacted -> no spend
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", "127.0.0.1")
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_MAX_CALLS_PER_HOUR", "2")
    assistant._CALLS.clear()
    assistant.ask(jb, "q", consent_cloud=True, transport=fake)
    assistant.ask(jb, "q", consent_cloud=True, transport=fake)
    with pytest.raises(PermissionError):
        assistant.ask(jb, "q", consent_cloud=True, transport=fake)
    assert len(calls) == 2
    assistant._CALLS.clear()


def test_local_mode_is_free_on_any_host(monkeypatch, jb):
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT", "local")
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", "0.0.0.0")
    assert assistant.ask(_fill(jb), "summary")["source"] == "local"


# ---- spend guard (fail-closed)
def _cloud_ready(monkeypatch):
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT", "cloud")
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_API_KEY", "k")
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_MODEL", "m")
    monkeypatch.delenv("PCB_SENTINEL_ASSISTANT_ALLOW_REMOTE_CLOUD", raising=False)
    monkeypatch.delenv("PCB_SENTINEL_API_TOKEN", raising=False)
    monkeypatch.setattr(assistant, "_CALLS", [])


def _fake(url, headers, payload):
    return {"content": [{"type": "text", "text": "ok"}]}


def test_cloud_refused_when_bind_host_unknown(monkeypatch, jb):
    _cloud_ready(monkeypatch)
    monkeypatch.delenv("PCB_SENTINEL_BIND_HOST", raising=False)       # e.g. started via plain uvicorn --host 0.0.0.0
    assert "address is unknown" in assistant.cloud_blocked_reason()
    with pytest.raises(PermissionError):
        assistant.ask(_fill(jb), "q", consent_cloud=True, transport=_fake)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.5", "example.com"])
def test_cloud_refused_on_shared_hosts(monkeypatch, jb, host):
    _cloud_ready(monkeypatch)
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", host)
    with pytest.raises(PermissionError):
        assistant.ask(_fill(jb), "q", consent_cloud=True, transport=_fake)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "[::1]"])
def test_cloud_allowed_on_loopback(monkeypatch, jb, host):
    _cloud_ready(monkeypatch)
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", host)
    assert assistant.ask(_fill(jb), "q", consent_cloud=True, transport=_fake)["source"] == "cloud"


def test_remote_cloud_override_needs_api_token(monkeypatch, jb):
    _cloud_ready(monkeypatch)
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", "0.0.0.0")
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_ALLOW_REMOTE_CLOUD", "1")
    with pytest.raises(PermissionError):                              # flag alone is not enough
        assistant.ask(_fill(jb), "q", consent_cloud=True, transport=_fake)
    monkeypatch.setenv("PCB_SENTINEL_API_TOKEN", "t" * 20)
    assert assistant.ask(_fill(jb), "q", consent_cloud=True, transport=_fake)["source"] == "cloud"


def test_hourly_cap_and_bad_cap_value(monkeypatch, jb):
    _cloud_ready(monkeypatch)
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", "127.0.0.1")
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_MAX_CALLS_PER_HOUR", "2")
    for _ in range(2):
        assistant.ask(_fill(jb), "q", consent_cloud=True, transport=_fake)
    with pytest.raises(PermissionError, match="hourly cap"):
        assistant.ask(_fill(jb), "q", consent_cloud=True, transport=_fake)
    monkeypatch.setenv("PCB_SENTINEL_ASSISTANT_MAX_CALLS_PER_HOUR", "lots")
    assert assistant._hourly_limit() == 20                            # garbage value must not crash or disable the cap


def test_question_and_context_are_bounded(monkeypatch, jb):
    _cloud_ready(monkeypatch)
    monkeypatch.setenv("PCB_SENTINEL_BIND_HOST", "127.0.0.1")
    with pytest.raises(ValueError, match="too long"):
        assistant.ask(_fill(jb), "x" * (assistant.MAX_QUESTION_CHARS + 1), consent_cloud=True, transport=_fake)
    big = _fill(jb)
    big["checks"].append({"check_id": "x", "name": "x", "state": "FAIL", "message": "m",
                          "findings": [{"id": f"F-{i:08x}", "check_id": "x", "title": "t" * 500, "state": "FAIL", "severity": "ERROR",
                                        "explanation": "e" * 3000} for i in range(60)]})
    sent = {}
    assistant.ask(big, "q", consent_cloud=True, transport=lambda u, h, p: sent.update(p) or {"content": []})
    assert len(sent["messages"][0]["content"]) < assistant.MAX_CONTEXT_CHARS + 2000
