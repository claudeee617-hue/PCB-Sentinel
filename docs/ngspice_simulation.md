# ngspice simulation

The `simulation` check extracts passive RC, RL, LC and divider circuits from the
schematic and generates self-contained SPICE decks. Real ngspice runs when the
tool is available; otherwise the check stays `BLOCKED` for SPICE while showing
`analytically_estimated` waveforms.

## Safety and limits

- Decks are generated internally; uploaded `.cir`/`.lib` files are never used.
- Generated decks never contain `.control`, `.include`, `.lib` or `.inc`.
  A final regex guard rejects any deck that does.
- Component values must be finite and positive. Invalid circuits are skipped
  analytically and not simulated.
- One process per circuit with a timeout (`spice_timeout_s`, default 60 s,
  clamped 1..120 s), a temporary directory removed after each run, and a
  maximum of 5000 parsed waveform points.
- No active device models are invented. Active components without matching
  project models are reported as `INCONCLUSIVE`.

## Failure and convergence reporting

ngspice output is checked for error and abort markers (`timestep too small`,
`singular matrix`, `doAnalyses`, `gmin/source stepping failed`, `convergence`,
`simulation(s) aborted`) even when the process exits 0. A failed run:

- adds a `BLOCKED` finding with the failure kind and log tail;
- records `metrics.ngspice_failures`, `metrics.ngspice_failure_kinds` and
  `metrics.ngspice_failure_details`;
- keeps the analytical waveform, labels it `analytically_estimated`, and adds
  `simulation_error` to the waveform for the dashboard viewer.

A non-converged run is never reported as simulated.

## Topologies

| Type | Analysis | Metrics |
|---|---|---|
| `rc_lowpass` | transient step | `tau_s`, `fc_hz` |
| `rc_highpass` | transient step | `tau_s`, `fc_hz` |
| `rl_lowpass` | transient step | `tau_s`, `fc_hz` |
| `lc_lowpass` | transient step | `f0_hz` |
| `divider` | operating point | `vout_v`, `vin_v` |

Verified locally with extracted ngspice 42 on the DemoBoard sample: both the
RC low-pass and the divider simulated with `ngspice_failures == 0`.
