# P2 specialist engineering adapters

The adapters are opt-in analytical checks. They are **estimates**, never field-solver or
electromagnetic simulations, and every result says so in its evidence and metrics.

## Thermal (`thermal`)

Registered check: `thermal` (in the `Deep` profile; also selectable in `Custom`).

Inputs: `options.power_dissipation_w = {ref: watts}` (required). Optional:
`ambient_c` (default 25), `max_junction_c` (default 125), `theta_ja_c_per_w`,
`theta_jc_c_per_w`, `thermal_copper_area_mm2`, `thermal_copper_radius_mm` (default 5),
`convection_h_w_m2k` (default 10).

- Missing power data returns `BLOCKED`; no temperatures are guessed.
- If `theta_ja_c_per_w` is supplied: `Tj = T_ambient + P * theta_ja`.
- Otherwise: `R_theta_ja = theta_jc + 1/(h * A)`, where `A` is pad area plus track area
  within the radius. This is a crude steady-state copper-spreading estimate with low
  confidence, not a package thermal model.
- A component above `max_junction_c` produces a `WARNING`.
- Limitations: no CFD/FEA, no airflow model, no transient thermal impedance, copper area
  ignores planes/vias and temperature-dependent copper.

## SI/PI (`sipi`)

Registered check: `sipi` (in the `High-Speed` profile; also selectable in `Custom`).

Inputs: `options.stackup {er, h_mm, t_mm, type}`, `options.high_speed_nets`,
`options.net_currents`. Optional: `target_impedance_ohm`, `max_voltage_drop_v`,
`decoupling_radius_mm`, `copper_thickness_mm`.

- Impedance: quasi-static microstrip or stripline closed form on average net width.
- Return path: filled-zone containment on adjacent copper layers at track midpoints.
- Decoupling: distance check from IC power pads to capacitors connected to the same rail
  and ground.
- IR drop: 1D `R = rho * L / (w * t)`, `dV = I * R`, plus an average current-density value.
- Missing stackup/high-speed nets/currents returns `BLOCKED` with the missing keys listed;
  partial results are still shown.
- Limitations: no field solver, no S-parameters, no via/plane impedance, no current
  crowding or temperature rise; impedance uses average width.

## RF (`rf`)

Registered check: `rf` (in the `High-Speed` profile; also selectable in `Custom`).

Inputs: `options.rf_stackup` or `options.stackup {er, h_mm, t_mm, type}`, `options.rf_nets`,
`options.rf_frequency_hz`. Optional: `rf_target_impedance_ohm` (default 50),
`rf_max_electrical_length_deg` (default 90).

- Estimates Z0, effective permittivity (Hammerstad-Jensen approximation for microstrip),
  electrical length in degrees, one-way delay and width spread.
- Checks for a continuous filled reference plane on adjacent copper layers.
- Matching overview: lists series/shunt R, L, C on the RF net with first-order reactance at
  the operating frequency (`X_L = 2*pi*f*L`, `X_C = -1/(2*pi*f*C)`) and warns when no
  passive is found. This is not an S-parameter or full matching-network solution.
- Missing frequency, stackup or RF nets returns `BLOCKED`.
- Limitations: closed-form quasi-static estimates only; no full-wave EM solver, no
  S-parameters, no radiation/coupling/EMC compliance. **EMC remains intentionally
  unsupported** and is reported as `not_supported` in `/api/jobs/{jid}/adapters`.

## Adapter registry

`/api/jobs/{jid}/adapters` lists status, required inputs, whether the inputs are present,
evidence type, solver dependency and a `READY` or `BLOCKED: ...` state. `thermal`, `si_pi`
and `rf` are `implemented`; the full-wave EM solver adapter is explicitly `planned`, and
`emc` is `not_supported`.
