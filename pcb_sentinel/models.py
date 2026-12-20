"""Core data models and result states for PCB Sentinel."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any
import time
import uuid

# Result states (spec section 4.3). PASS and FAIL mean the check actually ran.
PASS = "PASS"
FAIL = "FAIL"
WARNING = "WARNING"
BLOCKED = "BLOCKED"
NOT_RUN = "NOT_RUN"
UNSUPPORTED = "UNSUPPORTED"
INCONCLUSIVE = "INCONCLUSIVE"
NOT_APPLICABLE = "NOT_APPLICABLE"

RESULT_STATES = [PASS, FAIL, WARNING, BLOCKED, NOT_RUN, UNSUPPORTED, INCONCLUSIVE, NOT_APPLICABLE]
NON_PASS_STATES = [BLOCKED, NOT_RUN, UNSUPPORTED, INCONCLUSIVE]

# Evidence types (spec section 5.4). "physically_measured" is reserved for imported lab data.
SIMULATED = "simulated"
ANALYTICALLY_ESTIMATED = "analytically_estimated"
STATIC_GEOMETRY = "static_geometry"
PHYSICALLY_MEASURED = "physically_measured"

CRITICAL = "CRITICAL"
ERROR = "ERROR"
INFO = "INFO"
SEVERITY_ORDER = {"CRITICAL": 0, "ERROR": 1, "WARNING": 2, "INFO": 3}


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


@dataclass
class Finding:
    check_id: str
    title: str
    explanation: str = ""
    why_it_matters: str = ""
    severity: str = "WARNING"  # CRITICAL | ERROR | WARNING | INFO
    state: str = FAIL
    category: str = "general"
    artifact: str = ""
    refs: dict = field(default_factory=dict)
    observed: Any = None
    expected: Any = None
    unit: str = ""
    evidence: str = ""
    evidence_type: str = STATIC_GEOMETRY
    suggested_fix: str = ""
    repair_tier: str = ""  # A | B | C | ""
    repair_risk: str = ""
    confidence: str = "high"  # high | medium | low
    source_file: str = ""
    source_line: int | None = None
    id: str = ""
    repair_action: str = ""  # id of a deterministic repair action, if any
    revalidation: str = ""  # status text after repair re-check

    def __post_init__(self) -> None:
        if not self.id:
            self.id = new_id("F-")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CheckResult:
    check_id: str
    name: str
    state: str = NOT_RUN
    category: str = "general"
    message: str = ""
    findings: list[Finding] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    planned_units: int = 1
    completed_units: int = 0
    duration_ms: float = 0.0
    artifacts: list[str] = field(default_factory=list)
    evidence_type: str = STATIC_GEOMETRY

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    def counts(self) -> dict:
        out = {s: 0 for s in RESULT_STATES}
        out[self.state] = out.get(self.state, 0) + 1
        for f in self.findings:
            out[f.state] = out.get(f.state, 0) + 1
        return out


@dataclass
class Stage:
    id: str
    name: str
    state: str = "pending"  # pending | running | done | skipped | failed
    started: float | None = None
    finished: float | None = None
    message: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Job:
    id: str = field(default_factory=lambda: new_id("J-"))
    project_id: str = ""
    profile: str = "Standard"
    status: str = "queued"  # queued | running | completed | failed | cancelled
    created_at: str = field(default_factory=now_iso)
    started_at: str = ""
    finished_at: str = ""
    stages: list[Stage] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)
    progress: dict = field(default_factory=dict)
    gate: str = ""
    gate_reason: str = ""
    toolchain: dict = field(default_factory=dict)
    options: dict = field(default_factory=dict)
    error: str = ""
    input_hashes: dict = field(default_factory=dict)
    report_hashes: dict = field(default_factory=dict)
    repair_txns: list[dict] = field(default_factory=list)
    repair_plan: list[dict] = field(default_factory=list)
    coverage: dict = field(default_factory=dict)
    waveforms: dict = field(default_factory=dict)
    ir_summary: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ToolInfo:
    name: str
    available: bool = False
    path: str = ""
    version: str = ""
    note: str = ""
    state: str = "BLOCKED"  # AVAILABLE | BLOCKED (failed or missing version execution)

    def to_dict(self) -> dict:
        return asdict(self)
