# Security and trust model

PCB Sentinel runs locally and has **no user accounts**. Anything that can reach the API
can upload archives, start CPU-heavy checks/ngspice, and modify working copies. Protect
it as you would a local admin service.

## Network exposure

- `pcb-sentinel serve` binds to `127.0.0.1` by default.
- Binding to a non-loopback address is refused unless:
  - `PCB_SENTINEL_API_TOKEN` is set to at least 16 characters, or
  - `PCB_SENTINEL_ALLOW_INSECURE_BIND=1` explicitly opts out (used by the Docker image,
    which must listen on `0.0.0.0` inside the container).
- With a token, every `/api` request except `/api/health` requires
  `Authorization: Bearer <token>`; comparison is constant-time.
- Without a token, the `Host` header must be a local hostname (blocks DNS rebinding).
  Additional names can be added with `PCB_SENTINEL_ALLOWED_HOSTS`.
- State-changing requests from another origin are refused by default. Allowed origins
  can be set with `PCB_SENTINEL_CORS_ORIGINS`; local dev ports are allowed by default.
- Publish Docker ports to loopback (`-p 127.0.0.1:8000:8000`) or set an API token before
  exposing the container to a wider network.

## Resource limits

| Control | Environment variable | Default |
| --- | --- | --- |
| Imports per hour (global) | `PCB_SENTINEL_MAX_IMPORTS_PER_HOUR` | 60 |
| Jobs per hour (global) | `PCB_SENTINEL_MAX_JOBS_PER_HOUR` | 120 |
| Data directory quota | `PCB_SENTINEL_MAX_DATA_MB` | 10240 MB |
| Concurrent jobs | `PCB_SENTINEL_MAX_CONCURRENT_JOBS` | 2 |
| Queued jobs | `PCB_SENTINEL_MAX_QUEUED_JOBS` | 8 |
| Job options size | fixed | 64 KB |
| ngspice process timeout | `spice_timeout_s` option | 60 s, clamped 1..120 s |

Limits return 429/503 with a retry hint where applicable. A per-job thread pool and
cancel flag bound long-running work.

## Archive and file handling

- ZIP imports are checked before and during extraction: allowed size, entry count,
  compression ratio, path traversal (`..`, absolute paths), symlinks, and total
  expanded size. Unsafe archives are rejected (`ArchiveRejected`, HTTP 400).
- Each upload is extracted into a per-project directory; file manifests and SHA-256
  hashes are recorded. Original and working copies are separated.
- Paths from archives/artifacts are not trusted as shell input. External tools are
  invoked with argument lists (no shell), absolute paths, and staged copies.
- KiCad runs use a scratch directory that the `kicad-cli-9` wrapper can access; this
  also avoids exposing the workspace path to the tool.

## External tools

- `kicad-cli` and `ngspice` are optional and detected at runtime.
- Versions are parsed from real `--version` output. Failed, malformed or unexpected
  version commands mark the tool unavailable/`BLOCKED`; they are never reported as
  working.
- Native ERC/DRC run only with KiCad 8+ (KiCad 7 lacks the commands and is `BLOCKED`).
- SPICE decks for extracted passive circuits are generated internally. Uploaded `.cir`
  or `.lib` files are never executed as arbitrary commands, and generated decks do not
  include `.control`, `.include`, `.lib` or `.inc` directives. Only validated finite
  passive values are used. Active device models are only recognized when present as
  project model text; missing models are `INCONCLUSIVE`, never invented.
- EMC compliance is unsupported and never claimed. Full-wave EM is not implemented.

## Datasheets, repair and secrets

- Datasheet PDF handling (feature branch): uploads are validated by extension, MIME
  type, `%PDF-` header, `%%EOF`, size and page limits; encrypted or active-content PDFs
  are rejected; parsing is local with no macro/script execution; raw PDFs are discarded
  and only extracted JSON is stored. Extracted values carry page references,
  confidence, warnings and require manual verification.
- Repairs apply only to a working copy, create a transaction and diff, re-run checks for
  regression validation, and can be undone. Rejected repairs do not alter the project.
- API keys/tokens belong in environment variables or project secrets, never in commits,
  job files, logs or the browser bundle. The optional assistant does not send project
  source directories; cloud mode is opt-in.

## Reporting and evidence integrity

- Reports include input hashes, tool versions, coverage, scope and limitations.
- Missing tools/data produce `BLOCKED`/`INCONCLUSIVE`, not `PASS`.
- Analytical calculations are labeled `analytically_estimated`; only real tool output
  is labeled `simulated`/native.
- Do not put secrets or personal data into a project archive or support bundle.

## Operator checklist

1. Keep default loopback binding unless you add a strong token.
2. Set `PCB_SENTINEL_API_TOKEN` (16+ random characters) if binding beyond localhost.
3. Keep Docker port publication on `127.0.0.1`.
4. Run untrusted boards in a disposable container/VM; this is not a hostile-code
   sandbox for arbitrary KiCad/PDF/SPICE inputs beyond the controls above.
5. Review repair diffs and manual-verification flags before fabrication.
