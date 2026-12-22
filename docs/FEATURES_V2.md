# PCB Sentinel v2 feature matrix (F01-F50)

This page maps every feature in the v2 handoff (Freebuff 30 + Claude 20) to the
code, API and dashboard in this repository. Nothing here requires a paid API,
a cloud key or an external vendor service. Missing inputs stay `BLOCKED`,
`NOT_TESTED` or `LIMITED`; estimates are labelled `analytically_estimated`.

## Dashboard views

| View | Features |
| --- | --- |
| Congestion heatmap | F07 |
| Panelization | F19 |
| Routing advisors | F06, F09, F10 |
| Fab tools | F17, F18, F20, F23, F48 |
| Specialist analyses | F01-F05, F08, F11-F15, F24, F25, F28, F33, F34, F44, F47 (with simulation charts for power-on, reset RC, I2C rise time and thermal transient) |
| Net explorer | P1.4 (net geometry + schematic pins) |
| BOM assistant | P1.6 (local BOM checks + supplied datasheet metadata comparison) |
| 3D viewer | P1.7 (interactive rotate/zoom/explode bounding-box viewer) |
| Insights & docs | F16, F26, F27, F29, F49, F50 |
| Stack, 3D & firmware | F30, F31, F32, F35, F41, F42, F43, F45 |
| Reviews & release | F21, F22, F36, F37, F38, F39, F40, F46 |
| Existing views (Compare runs, Project history, Simulation, etc.) | F48 CI/compare helpers, existing checks |

## Feature matrix

| ID | Feature | Status | Where | Honesty notes |
| --- | --- | --- | --- | --- |
| F01 | Net classification | Implemented (local estimate) | `engine/specialists.py`, `/api/jobs/{id}/net-classification` | Names, pin names/types and declared options only; low confidence when only names match. |
| F02 | Net criticality index | Implemented (local estimate) | `specialists.net_criticality`, `/net-criticality` | Weights are exposed and configurable; not a calibrated failure probability. |
| F03 | Copper path resistance | Implemented (local estimate) | `specialists.copper_resistance`, `/copper-resistance` | Needs declared copper thickness; voltage drop needs declared current; via resistance needs via geometry. |
| F04 | Via reliability analyzer | Implemented (geometry only) | `specialists.via_reliability`, `/via-reliability` | Checks annular ring/drill geometry; never infers plating quality or lifetime. |
| F05 | Return path analyzer | Implemented (heuristic) | `specialists.return_path_analyzer`, `/return-path` | Reports layer changes, vias and zone presence; no EM solver. |
| F06 | Routing advisor | Implemented (advisory) | `engine/toolkit.py`, `/routing-advisor`, Dashboard **Routing advisors** | L-shaped candidates only; obstacle/clearance/DRC not solved; no edits. |
| F07 | Routing congestion heatmap | Implemented | `engine/congestion.py`, `/congestion`, Dashboard **Congestion heatmap** | Geometry density, not an electrical simulation. |
| F08 | Differential pair auditor | Implemented (estimate + delay estimate) | `specialists.differential_pair_auditor`, `/differential-pairs` | Needs `options.diff_pairs`; checks skew, vias and average width; adds first-order propagation delay/skew from declared `options.stackup.er`; no field solver. |
| F09 | Trace optimization advisor | Implemented (advisory) | `toolkit.trace_optimizer`, `/trace-optimizer` | Geometric detour/duplicate hints only; no edits. |
| F10 | Unrouted net recovery | Implemented (advisory) | `toolkit.unrouted_recovery`, `/unrouted-recovery` | Groups findings and suggests order; only native validation confirms completion. |
| F11 | Automated testbench generator | Implemented (safe templates) | `specialists.testbench_generator`, `/testbench-generator` | RC/RL/LC and divider templates; rejects `.control`/`.include`/`.lib`; no uploads included. |
| F12 | Monte Carlo simulation | Implemented (analytical) | `specialists.monte_carlo`, `/monte-carlo` | Only declared distributions; records seed, samples, model version and failures. |
| F13 | Worst-case analysis | Implemented (analytical) | `specialists.worst_case_analysis`, `/worst-case` | Evaluates declared supply/component corners on passive formulas only. |
| F14 | Power-on sequence simulator | Implemented (ngspice transient or analytical waveform) | `specialists.power_on_sequence`, `/power-on-sequence` | Generated PWL source deck + 1 kohm load per rail; ngspice run when installed, otherwise analytical linear-ramp waveform labelled `ANALYTICALLY_ESTIMATED`; no regulator/UVLO model. |
| F15 | Thermal stress explorer | Implemented (estimate + lumped RC transient) | `specialists.thermal_stress`, `/thermal-stress` | Requires power, theta_ja and ambient; optional `thermal_capacitance_j_per_k` adds a lumped single-RC transient curve; never thermal certification. |
| F16 | Manufacturer profile manager | Implemented | `profiles_store.py`, `/api/manufacturer-profiles`, Dashboard **Insights & docs > Fab profiles** | Built-ins are protected; custom profiles store source/revision; missing limits are not guessed. |
| F17 | Gerber-to-PCB comparator | Implemented (geometry) | `toolkit.gerber_compare`, `/gerber-compare` | Geometry-only comparison; arcs/macros approximated. |
| F18 | Drill map intelligence | Implemented | `toolkit.drill_intelligence`, `/drill-intelligence` | Via threshold is configurable; plating is not inferred. |
| F19 | Panelization planner | Implemented (preview) | `engine/panel.py`, `/panelization`, Dashboard **Panelization** | Preview only; preserves original board. |
| F20 | Assembly feasibility | Implemented | `toolkit.assembly_feasibility`, `/assembly-feasibility` | Lists not-tested items (3D coverage, polarity hints). |
| F21 | Component lifecycle monitor | Implemented (manual/source) | `toolkit.lifecycle_*`, `/api/lifecycle`, Dashboard **Reviews & release** | Manual/source-supplied only; no supplier database. |
| F22 | Alternative component finder | Implemented (comparison) | `toolkit.alternatives`, `/api/alternatives` | Field-by-field comparison; never auto-substitutes. |
| F23 | Component risk indicators | Implemented | `toolkit.component_risk`, `/component-risk` | Data-quality flags only; never counterfeit claims. |
| F24 | Footprint-to-datasheet comparator | Implemented (supplied data) | `specialists.footprint_datasheet_compare`, `/footprint-datasheet` | Compares supplied pin count/pitch only; no PDF vision claim. |
| F25 | Component derating dashboard | Implemented (supplied data) | `specialists.derating_dashboard`, `/derating` | Compares supplied stress/ratings and keeps revision/page evidence. |
| F26 | Natural language PCB search | Implemented (deterministic) | `engine/insights.py`, `/search`, Dashboard **Insights & docs** | Local deterministic search over findings/IR; no model required. |
| F27 | Engineering design review | Implemented | `insights.design_review`, `/review` | Separates facts, inferences, suggestions, missing evidence and limits. |
| F28 | Automatic root-cause analysis | Implemented (suggestions only) | `specialists.root_cause_analysis`, `/root-cause` | Clusters findings with supporting ids; never confirmed causes. |
| F29 | Engineering documentation generator | Implemented | `insights.generate_documentation`, `/documentation` | Markdown from real job data; includes limitations. |
| F30 | Voice-controlled engineering assistant | Implemented (text/local) | `toolkit.voice_command`, `/voice`, Dashboard **Stack, 3D & firmware** | Local text command; no audio stored; optional browser speech only; no destructive action. |
| F31 | MCU pin conflict detector | Implemented | `toolkit.mcu_pin_conflicts`, `/mcu-pin-conflicts` | MCU keywords configurable; schematic net list only. |
| F32 | Firmware build integration | Implemented (metadata) | `toolkit.firmware_integration`, `/firmware` | Records supplied metadata only; does not compile/run firmware. |
| F33 | I2C/SPI/UART protocol auditor | Implemented (topology + I2C rise-time simulation) | `specialists.protocol_audit`, `/protocol-audit` | Topology checks; I2C rise time simulated from connected pull-up value + supplied `bus_capacitance_pf` (ngspice when installed, analytical 0.8473·R·C fallback). SPI/UART runtime stays NOT_TESTED. |
| F34 | Boot and reset analyzer | Implemented (reset RC transient + net inspection) | `specialists.boot_reset_analysis`, `/boot-reset` | Net/symbol inspection; reset R/C values give a generated RC transient (ngspice or analytical waveform); boot polarity/runtime NOT_TESTED; MCU requirements checked only when supplied. |
| F35 | Hardware-firmware traceability | Implemented (supplied map) | `toolkit.hardware_firmware_trace`, `/firmware-trace` | Net-name presence only; not electrical behaviour. |
| F36 | Multi-user design reviews | Implemented (local foundation) | `toolkit.review_*`, `/reviews`, Dashboard **Reviews & release** | Local review notes only; not hosted collaboration. |
| F37 | Revision timeline | Implemented | `toolkit.revision_timeline`, `/api/projects/{id}/timeline` | Local runs, deltas and gate changes. |
| F38 | Engineering change orders (ECO) | Implemented (draft) | `engine/eco.py`, `/api/eco`, Dashboard **Reviews & release** | Draft only; not an approved change order. |
| F39 | Finding assignment system | Implemented | `toolkit.assignment_*`, `/assignments` | Status is separate from engineering PASS/FAIL. |
| F40 | Audit trail | Implemented (local hash chain) | `toolkit.audit_*`, `/audit` | Local append-only hash chain; not a remote tamper-proof log. |
| F41 | Interactive layer stack explorer | Implemented | `toolkit.layer_stack`, `/stack`, Dashboard **Stack, 3D & firmware** | Unknown dielectric data stays unknown. |
| F42 | 3D electrical component explorer | Implemented (interactive bounding-box viewer) | `toolkit.component_3d`, `/models3d`, Dashboard **3D viewer** | Pad-based bounding boxes, sides, display-estimated heights; rotate/zoom/explode/labels in canvas; no exact STEP/WRL mesh geometry. |
| F43 | Signal animation mode | Implemented (illustrative) | `toolkit.signal_animation`, `/signal-animation` | Illustrative path only; not a field solver or timing view. |
| F44 | Power distribution heatmap | Implemented (estimate/qualitative) | `specialists.power_heatmap`, `/power-heatmap` | Qualitative without declared currents; copper/current proxy only. |
| F45 | Exploded assembly animation | Implemented (data/order) | `toolkit.exploded_assembly`, `/exploded` | Illustrative order; no missing models invented. |
| F46 | One-click evidence/release package | Implemented | `engine/release.py`, `/release-package`, Dashboard **Reviews & release** | Reuses shared insight helpers; no uploaded source files or secrets. |
| F47 | Automated regression verification | Implemented | `specialists.regression_verification`, `/regression-verification` | Baseline comparison + read-only fixtures; never edits fixtures. |
| F48 | Manufacturer quote preparation | Implemented | `toolkit.quote_prep`, `/quote-prep` | Quote-ready BOM summary; no prices fetched, no supplier contact. |
| F49 | Project quality benchmarking | Implemented | `insights.benchmark`, `/benchmark` | Coverage/evidence ratios with published formulas; no opaque score. |
| F50 | Digital engineering passport | Implemented | `insights.digital_passport`, `/passport` | Revision evidence record; not a fabrication guarantee. |

## Tests

`tests/test_specialists.py` covers the specialist helpers, the shared release
package builder and the API routes. The full suite is `143 passed, 2 skipped`
without real KiCad/ngspice tools (`tests/test_v2_sim_lab.py` covers simulation
upgrades, P1 lab features and profile source citations). Related test files: `tests/test_insights.py`,
`tests/test_toolkit.py`, `tests/test_congestion.py`, `tests/test_panelization.py`,
`tests/test_eco.py`. See `docs/REMAINING_WORK_REPORT.md` for the v2.1 report and
the handoff list for Claude (P1.5 SPICE builder, real-tool verification, 3D mesh
rendering, deeper simulation models, firmware execution, PDF extraction).
