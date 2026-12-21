"""Network-exposure hardening: bind refusal, bearer token, Host/Origin checks, limits."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from pcb_sentinel import security
from pcb_sentinel.api import main as api_main
from pcb_sentinel.cli import main as cli_main

TOKEN = "t" * 24


@pytest.fixture()
def client():
    return TestClient(api_main.app)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (security.ENV_TOKEN, security.ENV_ALLOWED_HOSTS, security.ENV_ALLOW_INSECURE_BIND):
        monkeypatch.delenv(name, raising=False)


# ---------- binding ----------

def test_loopback_bind_is_always_allowed():
    for host in ("127.0.0.1", "localhost", "::1", "[::1]"):
        assert security.bind_refusal(host) == ""


def test_public_bind_refused_without_token():
    for host in ("0.0.0.0", "::", "192.168.1.20", "example.com"):
        assert "Refusing to listen" in security.bind_refusal(host)


def test_public_bind_allowed_with_token_or_explicit_opt_out(monkeypatch):
    monkeypatch.setenv(security.ENV_TOKEN, TOKEN)
    assert security.bind_refusal("0.0.0.0") == ""
    monkeypatch.delenv(security.ENV_TOKEN)
    monkeypatch.setenv(security.ENV_ALLOW_INSECURE_BIND, "1")
    assert security.bind_refusal("0.0.0.0") == ""


def test_short_token_is_rejected(monkeypatch):
    monkeypatch.setenv(security.ENV_TOKEN, "short")
    assert "at least" in security.bind_refusal("0.0.0.0")


def test_cli_serve_refuses_public_bind(capsys):
    assert cli_main(["serve", "--host", "0.0.0.0", "--port", "8765"]) == 2
    assert "Refusing to listen" in capsys.readouterr().err


# ---------- bearer token ----------

def test_token_required_for_api_but_not_health_or_dashboard(client, monkeypatch):
    monkeypatch.setenv(security.ENV_TOKEN, TOKEN)
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200
    r = client.get("/api/projects")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    assert client.get("/api/projects", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/projects", headers={"Authorization": f"Basic {TOKEN}"}).status_code == 401
    assert client.get("/api/projects", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


def test_token_blocks_import_and_job_creation(client, monkeypatch):
    monkeypatch.setenv(security.ENV_TOKEN, TOKEN)
    r = client.post("/api/projects/import", files={"file": ("a.zip", b"x", "application/zip")})
    assert r.status_code == 401
    assert client.post("/api/projects/P-1/jobs", json={}).status_code == 401


# ---------- Host / Origin (no token configured) ----------

def test_foreign_host_header_is_refused(client):
    r = client.get("/api/projects", headers={"Host": "evil.example.com"})
    assert r.status_code == 403 and "Host not allowed" in r.text


def test_extra_host_can_be_allowed(client, monkeypatch):
    monkeypatch.setenv(security.ENV_ALLOWED_HOSTS, "lab.example.com")
    assert client.get("/api/projects", headers={"Host": "lab.example.com:8000"}).status_code == 200


def test_cross_origin_post_is_refused(client):
    r = client.post("/api/projects/P-x/select", json={"candidate_id": "c"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/projects/P-x/select", json={"candidate_id": "c"}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_same_origin_post_passes_the_guard(client):
    # The guard lets it through; the handler then answers 404 for the unknown project.
    r = client.post("/api/projects/P-x/select", json={"candidate_id": "c"}, headers={"Origin": "http://testserver"})
    assert r.status_code == 404
    r = client.post("/api/projects/P-x/select", json={"candidate_id": "c"}, headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 404


# ---------- limits ----------

def test_import_rate_limit(client, monkeypatch):
    limit = security.HourlyLimit("PCB_SENTINEL_TEST_UNUSED", 1)
    monkeypatch.setattr(api_main, "IMPORT_LIMIT", limit)
    first = client.post("/api/projects/import", files={"file": ("a.zip", b"not a zip", "application/zip")})
    assert first.status_code == 400
    second = client.post("/api/projects/import", files={"file": ("a.zip", b"not a zip", "application/zip")})
    assert second.status_code == 429 and int(second.headers["retry-after"]) >= 1


def test_import_refused_over_storage_quota(client, monkeypatch):
    monkeypatch.setattr(api_main, "MAX_DATA_BYTES", 0)
    api_main.STORE.save_project({"id": "P-quota", "name": "q", "created_at": "", "status": "ready"})
    r = client.post("/api/projects/import", files={"file": ("a.zip", b"x", "application/zip")})
    assert r.status_code == 507


def test_job_options_size_and_rate_limit(client, sample_zip, no_external_tools, monkeypatch):
    r = client.post("/api/projects/import", files={"file": ("DemoBoard.zip", sample_zip.read_bytes(), "application/zip")})
    assert r.status_code == 200, r.text
    pid = r.json()["project"]["id"]
    big = {"junk": "x" * (70 * 1024)}
    assert client.post(f"/api/projects/{pid}/jobs", json={"options": big}).status_code == 400
    monkeypatch.setattr(api_main, "JOB_LIMIT", security.HourlyLimit("PCB_SENTINEL_TEST_UNUSED", 1))
    assert client.post(f"/api/projects/{pid}/jobs", json={"profile": "Quick"}).status_code == 200
    second = client.post(f"/api/projects/{pid}/jobs", json={"profile": "Quick"})
    assert second.status_code == 429 and "Retry-After" in second.headers


def test_hourly_limit_window():
    lim = security.HourlyLimit("PCB_SENTINEL_TEST_UNUSED", 2, window_s=0.2)
    assert lim.take() == 0 and lim.take() == 0
    assert lim.take() > 0
    import time
    time.sleep(0.25)
    assert lim.take() == 0


# ---------- simulation input ----------

def test_non_finite_component_values_are_ignored():
    from pcb_sentinel.engine.checks.simulation import _extract_passives

    def sym(ref, value):
        return SimpleNamespace(ref=ref, value=value, is_power=False,
                               pins=[SimpleNamespace(number="1"), SimpleNamespace(number="2")])

    sch = SimpleNamespace(
        symbols=[sym("R1", "9" * 400), sym("R2", "10k")],
        pin_to_net={("R1", "1"): "A", ("R1", "2"): "B", ("R2", "1"): "A", ("R2", "2"): "B"},
    )
    out = _extract_passives(SimpleNamespace(sch=sch))
    assert [p["ref"] for p in out] == ["R2"]


# ---------- SSE connection cap ----------

def test_lease_limit_global_per_key_release_and_expiry():
    lim = security.LeaseLimit("PCB_SENTINEL_TEST_UNUSED", 3, "PCB_SENTINEL_TEST_UNUSED2", 2, ttl_s=0.2)
    a1, a2 = lim.acquire("job-a"), lim.acquire("job-a")
    assert a1 and a2
    assert lim.acquire("job-a") is None                # per-job cap
    b1 = lim.acquire("job-b")
    assert b1 and lim.acquire("job-c") is None         # global cap (3)
    lim.release(a1)
    assert lim.acquire("job-c")                        # a slot freed up
    import time
    time.sleep(0.25)
    assert lim.active() == 0                           # leases that were never released expire
    lim.release(12345)                                 # releasing an unknown lease is harmless


def test_lease_limit_bad_env_falls_back(monkeypatch):
    monkeypatch.setenv("PCB_SENTINEL_TEST_BAD", "lots")
    lim = security.LeaseLimit("PCB_SENTINEL_TEST_BAD", 7, "PCB_SENTINEL_TEST_BAD", 5, ttl_s=1)
    assert (lim.total, lim.per_key) == (7, 5)


def _started_job(client, sample_zip, monkeypatch):
    r = client.post("/api/projects/import", files={"file": ("DemoBoard.zip", sample_zip.read_bytes(), "application/zip")})
    pid = r.json()["project"]["id"]
    j = client.post(f"/api/projects/{pid}/jobs", json={"profile": "Quick"})
    assert j.status_code == 200, j.text
    return j.json()["job_id"]


def test_stream_is_refused_with_429_when_cap_reached(client, sample_zip, no_external_tools, monkeypatch):
    jid = _started_job(client, sample_zip, monkeypatch)
    monkeypatch.setattr(api_main, "STREAMS", security.LeaseLimit("PCB_SENTINEL_TEST_UNUSED", 1, "PCB_SENTINEL_TEST_UNUSED2", 1, ttl_s=60))
    held = api_main.STREAMS.acquire(jid)
    r = client.get(f"/api/jobs/{jid}/stream?after=0")
    assert r.status_code == 429 and r.headers["retry-after"] == "5"
    assert client.get(f"/api/jobs/{jid}/events?after=0").status_code == 200   # polling still works
    api_main.STREAMS.release(held)


def test_stream_releases_its_slot_when_finished(client, sample_zip, no_external_tools, monkeypatch):
    jid = _started_job(client, sample_zip, monkeypatch)
    monkeypatch.setattr(api_main, "STREAMS", security.LeaseLimit("PCB_SENTINEL_TEST_UNUSED", 1, "PCB_SENTINEL_TEST_UNUSED2", 1, ttl_s=60))
    r = client.get(f"/api/jobs/{jid}/stream?after=0")
    assert r.status_code == 200 and '"type": "done"' in r.text
    assert api_main.STREAMS.active() == 0
    assert client.get(f"/api/jobs/{jid}/stream?after=0").status_code == 200   # slot is free again
    assert api_main.STREAMS.active() == 0


# ---------- response headers ----------

def test_security_headers_on_api_static_and_refusals(client, monkeypatch):
    ok = client.get("/api/health")
    for name in ("Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Permissions-Policy"):
        assert name in ok.headers, name
    csp = ok.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp and "default-src 'self'" in csp
    assert "'unsafe-inline'" not in csp.split("style-src")[0]          # scripts never get unsafe-inline
    assert ok.headers["X-Frame-Options"] == "DENY" and ok.headers["X-Content-Type-Options"] == "nosniff"
    refused = client.get("/api/projects", headers={"Host": "evil.example.com"})
    assert refused.status_code == 403 and "Content-Security-Policy" in refused.headers
    monkeypatch.setenv(security.ENV_TOKEN, TOKEN)
    assert "X-Frame-Options" in client.get("/api/projects").headers   # 401 responses too


def test_inline_script_is_allowed_by_hash_only():
    html = ('<html><head><script>window.__bootStart = performance.now();</script>'
            '<script type="module" src="/assets/app.js"></script></head></html>')
    csp = security.build_security_headers(html)["Content-Security-Policy"]
    script_src = [p for p in csp.split("; ") if p.startswith("script-src")][0]
    assert script_src.count("'sha256-") == 1                              # only the inline block, not the src= one
    assert "unsafe-inline" not in script_src and "unsafe-eval" not in script_src
    import base64, hashlib
    digest = base64.b64encode(hashlib.sha256(b"window.__bootStart = performance.now();").digest()).decode()
    assert f"'sha256-{digest}'" in script_src
