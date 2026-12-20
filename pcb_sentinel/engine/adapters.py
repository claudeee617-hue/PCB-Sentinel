"""P2.5 - specialist analyses as opt-in adapters: an honest registry, not new physics.

Lists what each analysis needs and whether THIS run supplied it. Nothing here runs a solver or invents a result;
unavailable/planned adapters are reported as such. EMC compliance is never claimed from 2D geometry.
"""
from __future__ import annotations

from .profiles import PROFILES


def _have(options: dict, key: str) -> bool:
    return bool(options.get(key))


def adapter_registry(options: dict | None = None, toolchain: dict | None = None) -> list[dict]:
    o = options or {}
    ng = bool(((toolchain or {}).get("ngspice") or {}).get("available"))
    return [
        {"id": "dc_drop", "name": "DC voltage drop / current density", "status": "implemented", "check": "analysis (power)",
         "requires": ["options.net_currents", "options.copper_thickness_mm (default 0.035)"],
         "inputs_present": _have(o, "net_currents"), "evidence_type": "analytically_estimated", "confidence": "low",
         "solver_dependency": "none (1D rho*L/(w*t) estimate; ignores planes, vias, temperature)",
         "state": "READY" if _have(o, "net_currents") else "BLOCKED: provide options.net_currents"},
        {"id": "impedance", "name": "Controlled impedance estimate", "status": "implemented", "check": "analysis (signal)",
         "requires": ["options.stackup {er, h_mm, t_mm, type}", "options.high_speed_nets"],
         "inputs_present": _have(o, "stackup"), "evidence_type": "analytically_estimated", "confidence": "low",
         "solver_dependency": "none (closed-form microstrip/stripline; no field solver)",
         "state": "READY" if _have(o, "stackup") else "BLOCKED: provide options.stackup"},
        {"id": "spice_schematic", "name": "Schematic-level SPICE", "status": "implemented", "check": "simulation",
         "requires": ["ngspice", "SPICE models for active parts"], "inputs_present": ng, "evidence_type": "simulated",
         "confidence": "medium", "solver_dependency": "ngspice (no PCB parasitics are extracted)",
         "state": "READY" if ng else "BLOCKED: ngspice not found"},
        {"id": "thermal", "name": "Thermal specialist estimate", "status": "implemented", "check": "thermal",
         "requires": ["options.power_dissipation_w {ref: W}", "optional theta_ja/theta_jc and copper area"],
         "inputs_present": _have(o, "power_dissipation_w") or _have(o, "component_power_w"),
         "evidence_type": "analytically_estimated", "confidence": "low-medium",
         "solver_dependency": "none (1D thermal resistance plus copper-area estimate; no CFD/FEA)",
         "state": "READY" if (_have(o, "power_dissipation_w") or _have(o, "component_power_w")) else "BLOCKED: provide options.power_dissipation_w"},
        {"id": "si_pi", "name": "SI/PI specialist adapter", "status": "implemented", "check": "sipi",
         "requires": ["options.stackup", "options.high_speed_nets", "options.net_currents"],
         "inputs_present": bool(o.get("stackup") or o.get("high_speed_nets") or o.get("net_currents")),
         "evidence_type": "analytically_estimated", "confidence": "low-medium",
         "solver_dependency": "none (closed-form impedance, return-path containment, decoupling distance and 1D IR drop)",
         "state": "READY" if (o.get("stackup") and o.get("high_speed_nets") and o.get("net_currents")) else "BLOCKED: provide options.stackup, high_speed_nets and net_currents"},
        {"id": "rf", "name": "RF specialist adapter", "status": "implemented", "check": "rf",
         "requires": ["options.rf_stackup or options.stackup", "options.rf_nets", "options.rf_frequency_hz"],
         "inputs_present": bool((o.get("rf_stackup") or o.get("stackup")) and o.get("rf_nets") and o.get("rf_frequency_hz")),
         "evidence_type": "analytically_estimated", "confidence": "low",
         "solver_dependency": "none (quasi-static transmission-line and first-order reactance only; no EM solver or S-parameters)",
         "state": "READY" if ((o.get("rf_stackup") or o.get("stackup")) and o.get("rf_nets") and o.get("rf_frequency_hz")) else "BLOCKED: provide rf_stackup/stackup, rf_nets and rf_frequency_hz"},
        {"id": "em_solver", "name": "Full-wave EM / SI solver", "status": "planned", "requires": ["external validated EM solver", "stackup and material models"],
         "inputs_present": False, "evidence_type": "n/a", "solver_dependency": "not implemented",
         "state": "NOT AVAILABLE: no EM solver is integrated; RF/SI results remain analytical estimates"},
        {"id": "emc", "name": "EMC compliance", "status": "not_supported", "requires": ["accredited lab measurement"],
         "inputs_present": False, "evidence_type": "n/a", "solver_dependency": "none",
         "state": "NOT SUPPORTED: compliance cannot be established by 2D geometry heuristics"},
    ]
