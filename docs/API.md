# HTTP API

Base URL: `http://127.0.0.1:8000` by default (`pcb-sentinel serve`).
All responses are JSON unless noted. `GET /api/health` is the only unauthenticated
endpoint when `PCB_SENTINEL_API_TOKEN` is set.

## Authentication and errors

- With `PCB_SENTINEL_API_TOKEN`: send `Authorization: Bearer <token>` on every `/api`
  call except `/api/health`.
- Without a token (loopback mode): the `Host` header must be a local name
  (`localhost`, `127.0.0.1`, `::1`, `testserver`), and state-changing requests must be
  same-origin. Cross-origin requests need `PCB_SENTINEL_CORS_ORIGINS`.
- Errors use FastAPI's `{"detail": "..."}` body. Common statuses: 400 bad input,
  401 missing/invalid token, 403 host/origin/feature refused, 404 unknown project/job,
  413 archive/options too large, 429 rate limit, 503 queue full or tool busy.

## Health, tools and profiles

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | `{status, product, version, time}` |
| GET | `/api/toolchain` | Detected `kicad-cli` and `ngspice` info; unavailable/failed versions report `available: false` and `BLOCKED` reasons |
| POST | `/api/toolchain/self-test` | Re-detect tools, smoke-test KiCad ERC/DRC command entry points, and run a generated ngspice RC transient; rate-limited; not a project verdict |
| GET | `/api/queue` | Concurrency limit, running and queued counts |
| GET | `/api/profiles` | Built-in profiles, manufacturer profiles and their checks |

## Projects

| Method | Path | Description |
| --- | --- | --- |
| POST | `/api/projects/import` | Multipart upload (`file`, optional `name`). Safely inspects/extracts ZIP, discovers candidates |
| GET | `/api/projects` | List projects |
| GET | `/api/projects/{pid}` | Project details, manifest, selected candidate |
| POST | `/api/projects/{pid}/select` | Select a candidate from a multi-project archive |
| POST | `/api/projects/{pid}/rename` | Rename project |
| GET | `/api/projects/{pid}/history/export` | Export project run history |
| POST | `/api/projects/{pid}/support-bundle` | Build a ZIP with selected jobs, reports and diagnostics |
| DELETE | `/api/projects/{pid}` | Delete project and its jobs |

## Jobs

Create a job:

```http
POST /api/projects/{pid}/jobs
Content-Type: application/json

{
  "profile": "Deep",
  "manufacturer": "generic-2layer",
  "options": {
    "supply_voltage_v": 5.0,
    "step_voltage_v": 1.0,
    "stackup": {"er": 4.2, "h_mm": 1.6, "t_mm": 0.035, "type": "microstrip"},
    "high_speed_nets": ["CLK"],
    "net_currents": {"VCC": 0.5}
  }
}
```

`options` is limited to 64 KB. `manufacturer` may be at top level or inside `options`.

| Method | Path | Description |
| --- | --- | --- |
| POST | `/api/projects/{pid}/jobs` | Queue a verification job; returns `{job_id, status}` |
| GET | `/api/jobs` | List jobs, optional `?project_id=` |
| GET | `/api/jobs/{jid}` | Full job: checks, findings, gate, progress, toolchain, hashes, waveforms summary, repair plan |
| GET | `/api/jobs/{jid}/events?after=N` | Poll persisted events after an index |
| GET | `/api/jobs/{jid}/stream` | Server-Sent Events progress stream |
| POST | `/api/jobs/{jid}/cancel` | Request cooperative cancellation |
| GET | `/api/jobs/{jid}/findings` | Findings list, optional filters |
| GET | `/api/jobs/{jid}/ir` | Intermediate representation summary and parsed artifacts |
| GET | `/api/jobs/{jid}/waveforms` | Waveform data keyed by circuit ID (simulated or analytically_estimated) |
| GET | `/api/jobs/{jid}/adapters` | Adapter status, inputs needed, limitations |
| POST | `/api/jobs/{jid}/repairs/apply` | Apply a planned repair to the working copy |
| POST | `/api/jobs/{jid}/repairs/undo` | Undo an applied repair transaction |
| GET | `/api/jobs/{jid}/report?format=...` | Download report (`html`, `json`, `csv`, `pdf`) |
| GET | `/api/jobs/{jid}/bundle` | Download result/support bundle ZIP |
| DELETE | `/api/jobs/{jid}` | Delete a job |

## Compare and assistant

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/compare?a=<jid>&b=<jid>` | Compare baseline A with candidate B; summary of new/fixed/regressed plus regression flag |
| GET | `/api/assistant/status` | Whether the optional assistant is enabled and its mode |
| POST | `/api/jobs/{jid}/assistant` | Ask a question over the job's findings; returns 403 when disabled. Local, offline answers only (no network call, no key) |

## Maintenance

| Method | Path | Description |
| --- | --- | --- |
| POST | `/api/maintenance/cleanup` | Prune old jobs above `keep_last`; returns dry-run preview unless explicitly applied |
| GET | `/` | Serves the built dashboard when `frontend/dist` exists |

## Example

```bash
curl -F 'file=@samples/DemoBoard.zip' http://127.0.0.1:8000/api/projects/import
curl -X POST -H 'Content-Type: application/json' \
  -d '{"profile":"Deep","manufacturer":"generic-2layer"}' \
  http://127.0.0.1:8000/api/projects/<PID>/jobs
curl http://127.0.0.1:8000/api/jobs/<JID>
curl http://127.0.0.1:8000/api/jobs/<JID>/waveforms
```

## Run options relevant to checks

`manufacturer`, `net_currents`, `copper_thickness_mm`, `stackup`,
`target_impedance_ohm`, `high_speed_nets`, `diff_pairs`,
`diff_pair_skew_tolerance_mm`, `supply_voltage_v`, `step_voltage_v`,
`decoupling_radius_mm`, `mask_margin_mm`, `silk_pad_margin_mm`, `checks` (custom check
list for the Custom profile). Unknown/missing inputs cause `BLOCKED` or
`INCONCLUSIVE` where a calculation cannot be trusted.

Feature branches add endpoints for datasheet extraction and specialist adapters; see
the branch descriptions and `docs/` on those branches.
