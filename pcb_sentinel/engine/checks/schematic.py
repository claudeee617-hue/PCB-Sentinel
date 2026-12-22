"""Schematic checks: native ERC adapter and internal static schematic checks."""
from __future__ import annotations

import json
import os
from collections import Counter

from ...ir import FAIL, PASS, WARNING, BLOCKED, INCONCLUSIVE, NOT_APPLICABLE, ERROR, INFO
from ...models import Finding
from .base import Check, aggregate_state, finding, register, run_tool


def _native_violation_schema_issue(violation, location: str) -> str:
    if not isinstance(violation, dict):
        return f"{location} is not a violation object."
    for key, expected in (("type", str), ("description", str), ("severity", str), ("items", list)):
        if not isinstance(violation.get(key), expected):
            return f"{location} is missing a valid {key} field."
    return ""


def native_erc_schema_issue(data) -> str:
    """Reject unknown report shapes rather than silently treating them as zero violations."""
    if not isinstance(data, dict) or not isinstance(data.get("sheets"), list):
        return "ERC JSON report is missing the required sheets array."
    if not data["sheets"]:
        return "ERC JSON report contains no sheet records."
    for sheet_index, sheet in enumerate(data["sheets"]):
        if not isinstance(sheet, dict) or not isinstance(sheet.get("violations"), list):
            return f"ERC JSON sheet {sheet_index} is missing the required violations array."
        for violation_index, violation in enumerate(sheet["violations"]):
            issue = _native_violation_schema_issue(
                violation, f"ERC JSON sheet {sheet_index} violation {violation_index}"
            )
            if issue:
                return issue
    return ""


@register
class ProjectIntegrityCheck(Check):
    id = "project_integrity"
    name = "Project integrity and parse status"
    category = "project"
    description = "Checks that project files parsed, required design files exist and versions are supported."
    critical = True

    def plan_units(self, ctx):
        return max(1, len(ctx.project.manifest))

    def run(self, ctx):
        p = ctx.project
        findings: list[Finding] = []
        if p.errors:
            for e in p.errors:
                findings.append(finding(self.id, "Project parse error", state=FAIL, severity=ERROR,
                                        category="project", explanation=e, why_it_matters="A file could not be parsed, so checks that depend on it cannot run.",
                                        evidence=e, confidence="high"))
        if not p.board and not p.schematic:
            findings.append(finding(self.id, "No native KiCad design files found", state=BLOCKED, severity=ERROR,
                                    category="project", explanation="No .kicad_pcb or .kicad_sch file was found in the selected project.",
                                    why_it_matters="Design-intent checks need native source files.", evidence="manifest scan"))
        if p.board and not p.board.copper_layers:
            findings.append(finding(self.id, "PCB copper layers not detected", state=FAIL, severity=ERROR, category="project",
                                    explanation="The PCB file has no copper layer definitions.", evidence="kicad_pcb layers"))
        # version support
        for label, ver in (("schematic", p.schematic.version if p.schematic else ""),
                           ("PCB", p.board.version if p.board else "")):
            if ver:
                try:
                    y = int(ver)
                except ValueError:
                    y = 0
                # KiCad file format dates: 2021+ (KiCad 6/7/8/9)
                if y and y < 20200000:
                    findings.append(finding(self.id, f"Unsupported {label} file version", state=INCONCLUSIVE, severity=WARNING,
                                            category="project", explanation=f"File format version {ver} is older than supported KiCad 6+ formats.",
                                            why_it_matters="Older formats may parse incorrectly.", evidence=f"version {ver}", confidence="medium"))
        state = aggregate_state(findings, PASS)
        msg = "Project files parsed" if state == PASS else f"{len(findings)} integrity issue(s)"
        return self.result(state, findings, msg, {"files": len(p.manifest)}, units=max(1, len(p.manifest)))


@register
class SchematicParseCheck(Check):
    id = "schematic_parse"
    name = "Schematic parse and connectivity extraction"
    category = "schematic"
    critical = True

    def plan_units(self, ctx):
        return max(1, len(ctx.sch.symbols)) if ctx.sch else 1

    def run(self, ctx):
        sch = ctx.sch
        if sch is None:
            return self.result(NOT_APPLICABLE, [], "No schematic file in project", units=1)
        findings: list[Finding] = []
        if sch.parse_errors:
            for e in sch.parse_errors:
                findings.append(finding(self.id, "Schematic parse error", state=FAIL, severity=ERROR, category="schematic",
                                        explanation=e, why_it_matters="Schematic checks cannot be trusted if parsing failed.",
                                        evidence=e, artifact="schematic"))
        if not sch.symbols:
            findings.append(finding(self.id, "No symbols found in schematic", state=INCONCLUSIVE, severity=WARNING,
                                    category="schematic", explanation="The schematic parsed but contains no symbols.",
                                    why_it_matters="Connectivity and parity checks need symbols.", evidence="symbol scan"))
        state = aggregate_state(findings, PASS)
        metrics = {
            "symbols": len(sch.symbols), "wires": len(sch.wires), "labels": len(sch.labels),
            "nets": len(sch.nets), "pins": sum(len(s.pins) for s in sch.symbols),
            "sheets": len(sch.source_files),
        }
        return self.result(state, findings, f"{len(sch.symbols)} symbols, {len(sch.nets)} nets", metrics,
                           units=max(1, len(sch.symbols)))


@register
class NativeErcCheck(Check):
    id = "native_erc"
    name = "Native KiCad ERC (kicad-cli)"
    category = "schematic"
    critical = True

    def plan_units(self, ctx):
        return 1

    def run(self, ctx):
        sch = ctx.sch
        if sch is None:
            return self.result(NOT_APPLICABLE, [], "No schematic file in project")
        tool = ctx.toolchain.get("kicad-cli", {})
        if not tool.get("available"):
            note = tool.get("note") or "kicad-cli is not available"
            return self.result(BLOCKED, [finding(self.id, "Native ERC not run: kicad-cli is unavailable", state=BLOCKED,
                                                 severity=WARNING, category="schematic",
                                                 explanation=note,
                                                 why_it_matters="Internal schematic checks run instead, but they do not replace KiCad ERC.",
                                                 evidence=note, confidence="high")],
                               f"kicad-cli unavailable; internal schematic_static checks still run ({note[:160]})",
                               metrics={"tool_state": "BLOCKED", "reason": note})
        from ...tools import native_checks_unsupported_reason
        why_not = native_checks_unsupported_reason(tool)
        if why_not:
            return self.result(BLOCKED, [finding(self.id, "Native ERC not run: installed kicad-cli is too old", state=BLOCKED,
                                                 severity=WARNING, category="schematic", explanation=why_not,
                                                 why_it_matters="KiCad's own ERC engine did not run; internal checks still do.",
                                                 evidence=tool.get("version", ""), confidence="high")],
                               "kicad-cli too old for ERC; internal checks still run")
        from ...tools import staged_kicad
        rel = ctx.project.candidate.get("files", {}).get("schematic") or ""
        with staged_kicad(ctx.project.source_dir, prefix="pcbs_erc_") as (work, out_dir):
            sch_path = (work / rel).resolve()
            out = str((out_dir / "erc.json").resolve())
            rc, so, se = run_tool([tool["path"], "sch", "erc", "--format", "json", "-o", out, str(sch_path)])
            raw = open(out, encoding="utf-8").read() if (rc == 0 and os.path.exists(out)) else ""
        if rc != 0 or not raw:
            return self.result(BLOCKED, [finding(self.id, "Native ERC failed to run", state=BLOCKED, severity=WARNING,
                                                 category="schematic", explanation=f"kicad-cli exited with code {rc}: {(se or so)[:300]}",
                                                 why_it_matters="ERC results are unavailable.", evidence=(se or so)[:500])],
                               "kicad-cli ERC failed")
        try:
            data = json.loads(raw)
        except Exception as e:
            return self.result(BLOCKED, [finding(self.id, "Native ERC report could not be parsed", state=BLOCKED,
                                                 severity=WARNING, category="schematic", explanation=str(e), evidence=out)],
                               "ERC report parse error")
        schema_issue = native_erc_schema_issue(data)
        if schema_issue:
            return self.result(BLOCKED, [finding(
                self.id, "Native ERC report schema is not recognized", state=BLOCKED,
                severity=WARNING, category="schematic", explanation=schema_issue,
                why_it_matters="An unknown native report format must not be interpreted as zero ERC violations.",
                evidence=out, confidence="high",
            )], "ERC report schema compatibility is BLOCKED",
               metrics={"tool_state": "BLOCKED", "reason": schema_issue})
        findings: list[Finding] = []
        sheets = data["sheets"]
        for sheet in sheets:
            for v in sheet.get("violations", []) or []:
                sev = str(v.get("severity", "warning")).lower()
                items = v.get("items", []) or []
                desc = v.get("description", "")
                refs = {}
                if items:
                    pos = items[0].get("pos", {}) if isinstance(items[0], dict) else {}
                    refs = {"x": pos.get("x"), "y": pos.get("y"), "items": [i.get("description", "") for i in items if isinstance(i, dict)]}
                findings.append(finding(
                    self.id, f"ERC: {v.get('type', 'violation')}", state=FAIL if sev == "error" else WARNING,
                    severity=ERROR if sev == "error" else WARNING, category="schematic",
                    explanation=desc, why_it_matters="KiCad ERC reported this schematic rule violation.",
                    evidence="; ".join(i.get("description", "") for i in items if isinstance(i, dict)),
                    refs=refs, artifact="schematic", confidence="high",
                ))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(findings)} ERC violation(s)", {"violations": len(findings)},
                           artifacts=["schematic"])


@register
class SchematicStaticCheck(Check):
    id = "schematic_static"
    name = "Schematic static checks (references, pins, labels, power)"
    category = "schematic"
    critical = True

    def plan_units(self, ctx):
        if not ctx.sch:
            return 1
        return max(1, len(ctx.sch.symbols) + len(ctx.sch.nets))

    def run(self, ctx):
        sch = ctx.sch
        if sch is None:
            return self.result(NOT_APPLICABLE, [], "No schematic file in project")
        findings: list[Finding] = []
        syms = [s for s in sch.symbols if not s.is_power]
        # duplicate references
        counts = Counter(s.ref for s in syms)
        for ref, n in counts.items():
            if n > 1:
                lines = [s.line for s in syms if s.ref == ref]
                findings.append(finding(self.id, f"Duplicate reference designator {ref}", state=FAIL, severity=ERROR,
                                        category="schematic", explanation=f"Reference {ref} is used by {n} symbols.",
                                        why_it_matters="Duplicate references break BOM, netlist and assembly mapping.",
                                        refs={"ref": ref, "lines": lines}, observed=n, expected=1, unit="symbols",
                                        suggested_fix="Re-annotate the schematic so every symbol has a unique reference.",
                                        repair_tier="B", confidence="high", artifact="schematic",
                                        source_file=sch.file, source_line=lines[0] if lines else None))
        for s in syms:
            if "?" in s.ref:
                findings.append(finding(self.id, f"Unannotated reference {s.ref}", state=FAIL, severity=ERROR,
                                        category="schematic", explanation=f"Symbol {s.ref} ({s.value}) is not annotated.",
                                        why_it_matters="Unannotated symbols cannot be matched to the PCB or BOM.",
                                        refs={"ref": s.ref, "x": s.x, "y": s.y}, suggested_fix="Run annotation in KiCad.",
                                        repair_tier="B", source_file=s.source_file, source_line=s.line))
            if s.in_bom and s.on_board and not s.footprint:
                findings.append(finding(self.id, f"Missing footprint assignment for {s.ref}", state=WARNING, severity=WARNING,
                                        category="schematic", explanation=f"Symbol {s.ref} ({s.value}) has no footprint assigned.",
                                        why_it_matters="The component cannot be placed on the PCB without a footprint.",
                                        refs={"ref": s.ref, "x": s.x, "y": s.y}, suggested_fix="Assign a footprint in KiCad.",
                                        repair_tier="B", source_file=s.source_file, source_line=s.line))
            if s.in_bom and not s.value:
                findings.append(finding(self.id, f"Missing value for {s.ref}", state=WARNING, severity=WARNING,
                                        category="schematic", explanation=f"Symbol {s.ref} has an empty value field.",
                                        why_it_matters="BOM and simulation need component values.",
                                        refs={"ref": s.ref, "x": s.x, "y": s.y}, suggested_fix="Set the component value.",
                                        repair_tier="B", source_file=s.source_file, source_line=s.line))
        # unconnected pins
        for ref, pin in sch.unconnected_pins:
            sym = next((s for s in syms if s.ref == ref), None)
            p = next((p for p in (sym.pins if sym else []) if p.number == pin), None)
            findings.append(finding(self.id, f"Unconnected pin {ref}.{pin}", state=FAIL, severity=ERROR,
                                    category="schematic", explanation=f"Pin {pin} of {ref} is not connected to any wire, label or no-connect marker.",
                                    why_it_matters="Floating pins cause ERC errors and can indicate a missing connection.",
                                    refs={"ref": ref, "pin": pin, "x": p.x if p else None, "y": p.y if p else None},
                                    suggested_fix="Connect the pin or add a no-connect marker if it is intentionally unused.",
                                    repair_tier="B", source_file=sym.source_file if sym else "", source_line=p.line if p else None))
        # single pin nets
        for net in sch.single_pin_nets:
            pins = sch.nets.get(net, [])
            findings.append(finding(self.id, f"Single-pin net {net}", state=WARNING, severity=WARNING,
                                    category="schematic", explanation=f"Net {net} connects only one pin: {pins}.",
                                    why_it_matters="A net with one pin is usually an accidental label or a missing connection.",
                                    refs={"net": net, "pins": [f"{r}.{p}" for r, p in pins]},
                                    suggested_fix="Check the label name and wire connection.", repair_tier="B"))
        # label conflicts
        for c in getattr(sch, "label_conflicts", []) or []:
            findings.append(finding(self.id, "Conflicting net labels on one net", state=FAIL, severity=ERROR,
                                    category="schematic", explanation=f"Labels {c['labels']} are shorted together on pins {c['pins']}.",
                                    why_it_matters="Different net names on one copper connection merge two nets.",
                                    refs={"pins": c["pins"], "nets": c["labels"]},
                                    suggested_fix="Remove the wrong label or split the wire.", repair_tier="B"))
        # pin electrical type conflicts
        for net, plist in sch.nets.items():
            etypes = []
            for ref, pin in plist:
                sym = next((s for s in syms if s.ref == ref), None)
                p = next((p for p in (sym.pins if sym else []) if p.number == pin), None)
                if p:
                    etypes.append((ref, pin, p.etype))
            outs = [e for e in etypes if e[2] in ("output", "power_out")]
            if len(outs) >= 2:
                findings.append(finding(self.id, f"Multiple outputs drive net {net}", state=FAIL, severity=ERROR,
                                        category="schematic", explanation=f"Net {net} has {len(outs)} output pins: {[f'{r}.{p}' for r, p, _ in outs]}.",
                                        why_it_matters="Two outputs on one net can fight each other electrically.",
                                        refs={"net": net, "pins": [f"{r}.{p}" for r, p, _ in outs]},
                                        suggested_fix="Check the schematic intent; use a passive pull or separate nets.", repair_tier="C"))
            power_ins = [e for e in etypes if e[2] == "power_in"]
            if power_ins and not any(e[2] in ("power_out", "output", "passive", "bidirectional") for e in etypes):
                findings.append(finding(self.id, f"Power input net {net} has no power source", state=WARNING, severity=WARNING,
                                        category="schematic", explanation=f"Net {net} has power input pins {[f'{r}.{p}' for r, p, _ in power_ins]} but no power output or passive source.",
                                        why_it_matters="KiCad ERC flags power input pins that are not driven.",
                                        refs={"net": net, "pins": [f"{r}.{p}" for r, p, _ in power_ins]},
                                        suggested_fix="Add a power output symbol (for example PWR_FLAG) or a regulator output.", repair_tier="B"))
        # hidden power pins
        for s in syms:
            hidden = [p for p in s.pins if p.hidden and p.etype == "power_in"]
            if hidden:
                findings.append(finding(self.id, f"Hidden power pins on {s.ref}", state=PASS, severity=INFO,
                                        category="schematic", explanation=f"{s.ref} has hidden power input pins: {[p.name for p in hidden]}.",
                                        why_it_matters="Hidden power pins connect implicitly and can surprise reviewers.",
                                        refs={"ref": s.ref, "pins": [p.number for p in hidden]},
                                        evidence="hidden power pin visibility report"))
        # no-connect on connected pin
        nc_pts = {(round(x, 2), round(y, 2)) for x, y in sch.no_connects}
        for s in syms:
            for p in s.pins:
                if (round(p.x, 2), round(p.y, 2)) in nc_pts:
                    net = sch.pin_to_net.get((s.ref, p.number))
                    if net and len(sch.nets.get(net, [])) > 1:
                        findings.append(finding(self.id, f"No-connect marker on connected pin {s.ref}.{p.number}", state=WARNING,
                                                severity=WARNING, category="schematic",
                                                explanation=f"Pin {s.ref}.{p.number} has a no-connect marker but is connected to net {net}.",
                                                why_it_matters="The marker hides a real connection or is left over from an edit.",
                                                refs={"ref": s.ref, "pin": p.number, "x": p.x, "y": p.y, "net": net},
                                                suggested_fix="Remove the no-connect marker or the wire.", repair_tier="B"))
        # footprint pin mapping vs PCB
        if ctx.board:
            fp_by_ref = ctx.board.refs()
            for s in syms:
                if not s.footprint or s.ref not in fp_by_ref:
                    continue
                fp = fp_by_ref[s.ref]
                sym_pins = {p.number for p in s.pins if p.number}
                pad_nums = {p.number for p in fp.pads if p.number}
                missing = sorted(sym_pins - pad_nums)
                if missing:
                    findings.append(finding(self.id, f"Footprint {fp.fp_name} for {s.ref} lacks symbol pins {missing}", state=WARNING,
                                            severity=WARNING, category="schematic",
                                            explanation=f"Symbol {s.ref} has pins {sorted(sym_pins)} but footprint pads are {sorted(pad_nums)}.",
                                            why_it_matters="A pin without a pad cannot be soldered or routed.",
                                            refs={"ref": s.ref, "pins": missing, "x": fp.x, "y": fp.y},
                                            suggested_fix="Choose a footprint with matching pad numbers.", repair_tier="B"))
        state = aggregate_state(findings, PASS)
        return self.result(state, findings, f"{len(findings)} schematic finding(s)",
                           {"symbols": len(syms), "nets": len(sch.nets)}, units=max(1, len(syms) + len(sch.nets)),
                           artifacts=["schematic"])
