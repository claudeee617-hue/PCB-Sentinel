# Using PCB Sentinel in pull requests (P2.3)

```yaml
# .github/workflows/pcb.yml
on: pull_request
jobs:
  pcb:
    runs-on: ubuntu-latest        # or a self-hosted runner that has kicad-cli 9 + ngspice
    steps:
      - uses: actions/checkout@v4
      - uses: claudeee617-hue/PCB-Sentinel/.github/actions/pcb-sentinel@main
        with:
          zip: hardware/board.zip
          profile: Standard
          fail-on: hold              # hold | review | not-approved | never
          baseline: ci/baseline_report.json   # optional; commit a known-good report.json
          fail-on-regression: "true"
```

- The report bundle, `compare.json` and `ci_summary.md` are uploaded as the `pcb-sentinel-report` artifact; the summary is also shown on the run page.
- Exit codes: `0` threshold met, `2` gate at/above `--fail-on` (or regression), `3` input/usage error.
- Hosted runners usually lack KiCad 9: native ERC/DRC then stay **BLOCKED** and, with `fail-on: review`, fail the job. Use a self-hosted runner to get native results.
- Files never leave the runner. The action makes no network calls beyond installing the package.
- Local equivalent: `pcb-sentinel verify board.zip --fail-on review --baseline old/report/report.json --fail-on-regression`
  and `pcb-sentinel compare old/report.json new/report.json`.
