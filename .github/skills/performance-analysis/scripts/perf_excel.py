"""Excel workbook generated from the canonical JSON. A view only: edits are not imported."""
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from perf_core import (CONFIDENCE_LEVELS, IMPACT_LEVELS, PerfError, improvement_pct, impact_level,
                       measurements_for, priority_score)
from perf_report import HONEST_LIMITS, ReportData, ref_text

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(bold=True, color="FFFFFF")
IMPACT_FILL = {"High": "F8D7DA", "Medium": "FFE8B3", "Low": "D6E8F7"}
WRAP = Alignment(wrap_text=True, vertical="top")
MAX_CELL = 32000

SHEETS = ["Summary", "Findings", "Call Paths", "Measurements", "Missing Inputs", "Change Log"]


def clean(value):
    """Make a value safe for a cell: strip control characters, cap length, never store a formula."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, (list, tuple)):
        value = "\n".join(str(v) for v in value)
    text = ILLEGAL_CHARACTERS_RE.sub("", str(value))
    return text[:MAX_CELL]


def put(sheet, row, col, value, bold=False):
    cell = sheet.cell(row=row, column=col)
    cell.value = clean(value)
    if isinstance(cell.value, str) and cell.value.startswith(("=", "+", "-", "@")):
        cell.data_type = "s"
    cell.alignment = WRAP
    if bold:
        cell.font = Font(bold=True)
    return cell


def write_table(sheet, headers, rows, widths):
    for col, header in enumerate(headers, 1):
        cell = sheet.cell(row=1, column=col, value=header)
        cell.fill, cell.font, cell.alignment = HEADER_FILL, HEADER_FONT, WRAP
        sheet.column_dimensions[get_column_letter(col)].width = widths[col - 1]
    for r, row in enumerate(rows, 2):
        for c, value in enumerate(row, 1):
            put(sheet, r, c, value)
    sheet.freeze_panes = "A2"
    if rows:
        sheet.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(headers)), len(rows) + 1)


def build_workbook(project):
    data = ReportData(project)
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    summary.column_dimensions["A"].width = 34
    summary.column_dimensions["B"].width = 100
    rows = [("Project", project.name), ("Operator", data.context.get("operator")), ("Generated", data.generated),
            ("Scope", data.scope_text()), ("Stack", data.stack_text()),
            ("Environment", data.context.get("environment") or "not provided"),
            ("Symptoms", "; ".join(data.context.get("symptoms", [])) or "none provided"),
            ("Data volumes", "; ".join("%s = %s" % (v.get("name"), v.get("value"))
                                       for v in data.context.get("dataVolumes", [])) or "none provided"),
            ("", ""), ("Active findings", data.counts["total"])]
    rows += [("%s impact (estimated)" % level, data.counts["byImpact"][level]) for level in IMPACT_LEVELS]
    rows += [(conf, data.counts["byConfidence"][conf]) for conf in CONFIDENCE_LEVELS]
    rows += [("Quick wins (High/Medium impact, effort S)", data.counts["quickWins"]),
             ("Independently reviewed", "%s%%" % data.counts["reviewedPct"]),
             ("Measurements recorded", len(data.measurements)), ("", ""), ("Honest limits", "")]
    rows += [("", text) for text in HONEST_LIMITS]
    for r, (label, value) in enumerate(rows, 1):
        put(summary, r, 1, label, bold=True)
        put(summary, r, 2, value)

    findings = wb.create_sheet("Findings")
    headers = ["Rank", "ID", "Title", "Journey", "Hops", "Category", "Anti-pattern", "Source", "Excerpt", "Mechanism",
               "Trigger", "Impact (Estimated)", "Impact basis", "Magnitude note", "Confidence", "How to confirm",
               "Recommendation", "Steps", "Before", "After", "Guidance", "Trade-offs", "Risk / retest", "Effort",
               "Priority score", "Stack pack", "Review", "Review notes", "Status", "Measured"]
    widths = [6, 8, 36, 22, 14, 14, 24, 38, 50, 60, 40, 12, 40, 40, 22, 50, 40, 50, 50, 50, 30, 40, 40, 8, 10, 18, 16,
              40, 10, 40]
    order = data.ranked + [f for f in data.findings if f.get("status", "Active") != "Active"]
    table = []
    for rank, f in enumerate(order, 1):
        rec = f["recommendation"]
        review = f.get("review") or {}
        measured = "; ".join("%s: %s -> %s %s (%s, %s)" % (m["metric"], m["before"], m.get("after", "-"), m["unit"],
                                                            m["source"], m["measuredOn"])
                             for m in measurements_for(data.measurements, f["id"]))
        table.append([rank if f.get("status", "Active") == "Active" else "", f["id"], f["title"], f["journey"],
                      ", ".join(f.get("callPathHopIds", [])), f["category"], f["antiPattern"],
                      ref_text(f["sourceRef"]), f["excerpt"], f["mechanism"], f["trigger"], impact_level(f),
                      f["estimatedImpact"]["basis"], f["estimatedImpact"]["magnitudeNote"], f["confidence"],
                      f["howToConfirm"], rec["summary"], rec["steps"], rec.get("before"), rec.get("after"),
                      rec.get("docsRef"), f["tradeoffs"], f["risk"], f["effort"], priority_score(f), f["stackPack"],
                      review.get("status") or "Not reviewed", review.get("notes"), f.get("status", "Active"),
                      measured])
    write_table(findings, headers, table, widths)
    for r, f in enumerate(order, 2):
        findings.cell(row=r, column=12).fill = PatternFill("solid", fgColor=IMPACT_FILL.get(impact_level(f), "FFFFFF"))

    paths = wb.create_sheet("Call Paths")
    rows = []
    for callpath in data.callpaths:
        for number, hop in enumerate(callpath["hops"], 1):
            linked = data.hop_findings.get(hop["id"], [])
            rows.append([callpath["journey"], number, hop["id"], hop["layer"], hop["name"],
                         ref_text(hop.get("sourceRef")), hop.get("evidence"), ", ".join(f["id"] for f in linked),
                         len(linked)])
    write_table(paths, ["Journey", "Order", "Hop", "Layer", "Name", "Source", "Evidence", "Findings",
                        "Finding count"], rows, [28, 7, 10, 14, 34, 44, 60, 20, 10])

    meas = wb.create_sheet("Measurements")
    rows = [[m["id"], m["findingId"], m["metric"], m["unit"], m["before"], m.get("after"), improvement_pct(m),
             m["source"], m["measuredOn"], m.get("environment"), m.get("notes"), m.get("recordedBy"),
             m.get("recordedAt")] for m in data.measurements]
    write_table(meas, ["ID", "Finding", "Metric", "Unit", "Before", "After", "Reduction % (derived)", "Source",
                       "Measured on", "Environment", "Notes", "Recorded by", "Recorded at"], rows,
                [8, 9, 30, 12, 12, 12, 14, 44, 14, 24, 40, 18, 24])

    miss = wb.create_sheet("Missing Inputs")
    write_table(miss, ["Missing input", "Why it matters"], [[m["item"], m["why"]] for m in data.missing], [60, 90])

    log = wb.create_sheet("Change Log")
    write_table(log, ["At", "By", "Action", "Target", "Detail"],
                [[e["at"], e["by"], e["action"], e["target"], e.get("detail")] for e in data.changelog],
                [26, 20, 22, 24, 80])
    return wb


def build_excel(project):
    wb = build_workbook(project)
    try:
        wb.save(str(project.workbook_path))
    except PermissionError:
        raise PerfError("Cannot write %s. Close it in Excel and retry." % project.workbook_path)
    return project.workbook_path
