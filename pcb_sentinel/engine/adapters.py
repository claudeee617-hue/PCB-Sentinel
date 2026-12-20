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
        {"id": "thermal", "name": "Thermal estimate", "status": "planned", "requires": ["stack-up", "materials", "power per part", "boundary conditions"],
         "inputs_present": False, "evidence_type": "n/a", "solver_dependency": "not implemented",
         "state": "NOT AVAILABLE: planned; needs stack-up, material and boundary data plus a solver adapter"},
        {"id": "si_pi_rf", "name": "SI / PI / RF solver", "status": "planned", "requires": ["external solver", "validated models"],
         "inputs_present": False, "evidence_type": "n/a", "solver_dependency": "not implemented",
         "state": "NOT AVAILABLE: planned; will require a real solver and validated model inputs"},
        {"id": "emc", "name": "EMC compliance", "status": "not_supported", "requires": ["accredited lab measurement"],
         "inputs_present": False, "evidence_type": "n/a", "solver_dependency": "none",
         "state": "NOT SUPPORTED: compliance cannot be established by 2D geometry heuristics"},
    ]
