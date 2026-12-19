# FREEBUFF_TASKS.md - one-shot task list (read AGENTS.md first)

Goal: publish this folder to GitHub `claudeee617-hue/PCB-Sentinel` (branch `main`), run CI, and report the exact results.
Rules: never fake a result, never edit anything under `pcb_sentinel/` or `tests/` to make a check pass, never paste secrets/tokens into files or reports. If a step fails, stop that step, keep the real error text, and continue with the next independent step.

## 0. Preflight (run from this folder; stop and report if any fails)
```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q            # expect: 39 passed, 2 skipped (41 passed if KiCad 9 + ngspice are installed)
(cd frontend && npm ci --no-audit --no-fund && npm run build)
grep -RIn --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git -E "ghp_|github_pat_|BEGIN (RSA|OPENSSH) PRIVATE KEY" . || echo "no secrets found"
```

## 1. Push to GitHub
The remote repo already holds a partial, older copy of the root files. This folder is a superset, so keep this folder's version.
```bash
git init -b main 2>/dev/null || true
git remote get-url origin >/dev/null 2>&1 || git remote add origin https://github.com/claudeee617-hue/PCB-Sentinel.git
git fetch origin main
git reset origin/main          # keeps working tree, adopts remote history
git add -A
git status --short | head -50  # sanity: pcb_sentinel/, frontend/, tests/, samples/, screenshots/ must be present; no .venv, node_modules, data/, out/
git commit -m "PCB Sentinel v1.4: full source, Docker, CI"
git push -u origin main
```
If `git push` asks for login, use the already-authenticated `gh` CLI (`gh auth status`) or tell the user exactly what is missing. Do not ask the user to paste a token into chat.

## 2. Check CI (GitHub Actions)
```bash
gh run list --limit 5
gh run watch                   # or poll until the latest run finishes
gh run view --log-failed       # only if a job failed
```
Four jobs must be green: `tests`, `frontend`, `real-tools`, `docker`.
- `real-tools` runs doctor/pytest/verify under `sudo` because the `kicad-cli-9` wrapper needs root (mount + chroot). Expected: 41 passed, 0 skipped, verify exit code 2 (gate HOLD).
- `docker` expects health JSON with version 1.4.0 and `ngspice.available == true`. KiCad stays BLOCKED in the image by design.

## 3. Optional, only if Docker is available locally
```bash
docker build -t pcb-sentinel:1.4 .
docker run --rm -d --name ps -p 8000:8000 pcb-sentinel:1.4
curl -s http://127.0.0.1:8000/api/health ; curl -s http://127.0.0.1:8000/api/toolchain ; docker rm -f ps
```

## 4. Repo polish (small, safe)
- In the GitHub repo settings (or `gh repo edit`): description "Software-first PCB verification, simulation and constrained auto-repair for KiCad projects", keep existing topics.
- Add a `LICENSE` file (MIT, holder `claudeee617-hue`, year 2026) only if none exists.
- Do not enable GitHub Pages yet.

## 5. Final report (copy this block back to the user, filled with REAL output)
```
push:        OK / FAILED (+ error text)
commit:      <sha>
CI run url:  <url>
tests:       PASS / FAIL (+ failing job name and the first error lines)
frontend:    PASS / FAIL
real-tools:  PASS / FAIL
docker:      PASS / FAIL
local pytest: <last line of output>
notes:       anything unexpected
```
