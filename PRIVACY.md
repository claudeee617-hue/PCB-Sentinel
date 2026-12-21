# Privacy

PCB Sentinel is local-first: it runs on your own machine and works on files you give it. This page says what it stores, what leaves your machine, and how to delete things. It is a description of the software, not legal advice; if you process other people's designs, check your own obligations (NDA, employer policy, GDPR where personal data is involved).

## What is stored, and where
- Everything lives in one folder: `PCB_SENTINEL_DATA` (default `./data` in the folder where you start the server).
- For each imported project: the uploaded ZIP (`upload.zip`, kept read-only), the extracted files, any working copies created by repairs, and a SQLite database (`sentinel.db`) of projects and jobs.
- For each run: findings, reports, result bundles and event logs.
- **Datasheet PDFs** you upload in the dashboard are parsed locally (`pypdf`) and the raw PDF is discarded. What is stored under the run is the extracted result as JSON: the file name, size and SHA-256, and short text lines (up to about 240 characters each) copied from the datasheet as evidence for each candidate value, with page numbers. Datasheets are usually copyrighted by their publisher, so treat those stored excerpts and any support bundle or report that includes them accordingly, and only upload datasheets you are allowed to use.
- Nothing is encrypted at rest and nothing is removed automatically. Anyone who can read that folder can read your designs, so use normal disk permissions or an encrypted disk.
- The designs may contain things that identify people (author names in title blocks, comments, supplier part numbers). They are kept as uploaded.

## What leaves your machine
- **Nothing by default.** There is no telemetry, analytics, crash reporting, update check, CDN, web font or other third-party request. The dashboard loads only files served by your own server.
- **Ask Sentinel, `cloud` mode only** (off by default; you must set `PCB_SENTINEL_ASSISTANT=cloud` and your own `PCB_SENTINEL_ASSISTANT_API_KEY`, and confirm each question). It sends the text of your question and a summary of the run to `https://api.anthropic.com/v1/messages`: gate, check names and states, and up to 40 findings with their explanations, component references, net names, observed and expected values, and evidence text. It does not send your design files, the uploaded ZIP or raw Gerber/KiCad data. What Anthropic does with that text is governed by your agreement with Anthropic. The server refuses cloud mode unless it is known to listen only on this machine, and caps it at 20 calls per hour.
- `local` mode answers from the recorded findings and sends nothing.
- KiCad (`kicad-cli`) and ngspice are run as local programs on your machine.

## Deleting your data
- Dashboard: **Project history** can delete a run or a whole project; **maintenance cleanup** removes old runs (it is a dry run unless you confirm).
- API: `DELETE /api/jobs/{id}`, `DELETE /api/projects/{id}`, `POST /api/maintenance/cleanup`.
- Or delete the `PCB_SENTINEL_DATA` folder (stop the server first). Backups and copies you made yourself are your responsibility.
- A support bundle you export is a copy: it leaves out project source files and environment variables and replaces fields named like key, token, secret, password or authorization with `[REDACTED]`, but it still contains finding text, component references and net names. Review it before sending it to anyone.

## If you host it for other people
The software has one shared bearer token and no per-user accounts or per-user data separation: everyone who has the token sees every project on that server. Do not use a shared instance for confidential designs of different clients. See the Network safety section of the README.

## Contact
Questions or privacy problems: open an issue at https://github.com/claudeee617-hue/PCB-Sentinel/issues (do not post design files or secrets there).
