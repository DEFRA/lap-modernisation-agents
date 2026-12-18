"""Self-contained HTML dashboards (inline CSS/JS, no external resources, works offline).

All data from the application under test is treated as untrusted and HTML-escaped.
"""
import html
from pathlib import Path

from uat_core import (OUTCOMES, SEVERITIES, XM_MODULE, active_scenarios, effective_results, find_run, latest_run_no,
                      module_order, now_iso, outcome_of, pass_rate, requirement_coverage, safe_slug,
                      scenario_accounts, summarise)

STATUS_CLASS = {"As Expected": "ok", "Issue": "bad", "Blocked": "warn",
                "Pending human confirmation": "warn", "Not Run": "none"}
STATUS_COLOUR = {"As Expected": "#2e7d32", "Issue": "#c62828", "Blocked": "#ef6c00",
                 "Pending human confirmation": "#f9a825", "Not Run": "#9e9e9e"}

CSS = """
:root{--ok:#2e7d32;--bad:#c62828;--warn:#ef6c00;--none:#757575;--ink:#1d1d1b;--bg:#f3f2f1;--card:#fff;--line:#d8d8d8;--blue:#1d70b8}
*{box-sizing:border-box}body{font-family:Segoe UI,Arial,sans-serif;margin:0;background:var(--bg);color:var(--ink);line-height:1.4}
header{background:#0b0c0c;color:#fff;padding:16px 28px}header h1{margin:0;font-size:22px}header .meta{font-size:13px;color:#ddd;margin-top:6px}
nav{background:var(--blue);padding:8px 28px}nav a{color:#fff;margin-right:18px;font-size:14px}
main{padding:20px 28px;max-width:1500px;margin:auto}h2{margin:28px 0 10px;font-size:18px;border-bottom:3px solid var(--blue);padding-bottom:4px}
.cards{display:flex;flex-wrap:wrap;gap:12px}.card{background:var(--card);border:1px solid var(--line);border-top:5px solid var(--none);border-radius:4px;padding:12px 16px;min-width:140px;flex:1}
.card .n{font-size:30px;font-weight:700}.card .l{font-size:13px;color:#444}.card .d{font-size:12px;color:#555;margin-top:2px}
.card.ok{border-top-color:var(--ok)}.card.bad{border-top-color:var(--bad)}.card.warn{border-top-color:var(--warn)}.card.blue{border-top-color:var(--blue)}
.grid{display:grid;grid-template-columns:minmax(260px,320px) 1fr;gap:20px;align-items:start}
.panel{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:14px}
table{border-collapse:collapse;width:100%;background:var(--card);font-size:13px}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:#1f3864;color:#fff;position:sticky;top:0}tr:nth-child(even) td{background:#fafafa}
.badge{display:inline-block;padding:2px 8px;border-radius:10px;color:#fff;font-size:12px;font-weight:600;white-space:nowrap}
.badge.ok{background:var(--ok)}.badge.bad{background:var(--bad)}.badge.warn{background:var(--warn)}.badge.none{background:var(--none)}
.bar{display:flex;height:16px;border-radius:3px;overflow:hidden;background:#e0e0e0;min-width:160px}.bar span{display:block;height:100%}
.legend span{display:inline-block;margin-right:14px;font-size:13px}.legend i{display:inline-block;width:12px;height:12px;margin-right:4px;vertical-align:middle}
.att{border-left:5px solid var(--warn);background:#fff8e1;padding:8px 12px;margin:6px 0}.att.red{border-color:var(--bad);background:#fdecea}.att.green{border-color:var(--ok);background:#e8f5e9}
.filters{display:flex;flex-wrap:wrap;gap:10px;margin:10px 0}.filters select,.filters input{padding:6px;border:1px solid #888;border-radius:3px}
tr.detail{display:none}tr.detail.open{display:table-row}tr.detail td{background:#f8fbff!important}
.toggle{cursor:pointer;background:none;border:0;color:var(--blue);font-weight:700;font-size:14px}
pre{white-space:pre-wrap;background:#f6f6f6;border:1px solid var(--line);padding:8px;margin:4px 0}blockquote{margin:4px 0;padding:6px 10px;border-left:4px solid var(--blue);background:#eef5fb}
.sub{font-size:12px;color:#555}.kv b{display:inline-block;min-width:130px}.thumb{max-height:120px;border:1px solid var(--line);margin:4px}
@media print{nav,.filters,.toggle{display:none}tr.detail{display:table-row}body{background:#fff}header{background:#fff;color:#000}header .meta{color:#000}}
"""

JS = """
function toggleRow(btn){var tr=btn.closest('tr').nextElementSibling;tr.classList.toggle('open');btn.setAttribute('aria-expanded',tr.classList.contains('open'));}
function applyFilters(){
 var f={o:val('f-outcome'),t:val('f-type'),r:val('f-role'),p:val('f-priority'),q:(document.getElementById('f-text').value||'').toLowerCase()};
 document.querySelectorAll('tr.srow').forEach(function(tr){
  var ok=(!f.o||tr.dataset.outcome===f.o)&&(!f.t||tr.dataset.type===f.t)&&(!f.p||tr.dataset.priority===f.p)&&(!f.r||(tr.dataset.roles||'').split('|').indexOf(f.r)>=0)&&(!f.q||tr.textContent.toLowerCase().indexOf(f.q)>=0);
  tr.style.display=ok?'':'none';var d=tr.nextElementSibling;if(!ok){d.classList.remove('open');d.style.display='none';}else{d.style.display='';}
 });}
function val(id){return document.getElementById(id).value;}
"""


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def badge(outcome):
    return '<span class="badge %s">%s</span>' % (STATUS_CLASS.get(outcome, "none"), esc(outcome))


def card(label, number, css="", detail=""):
    return ('<div class="card %s"><div class="n">%s</div><div class="l">%s</div><div class="d">%s</div></div>'
            % (css, esc(number), esc(label), esc(detail)))


def delta_text(now, before, good_when_down=False):
    if before is None:
        return ""
    diff = now - before
    if diff == 0:
        return "no change vs previous run"
    arrow = "up" if diff > 0 else "down"
    return "%s %+d vs previous run" % (arrow, diff)


def donut(counts):
    total = counts["total"] or 1
    radius, circumference, offset, parts = 15.9155, 100.0, 25.0, []
    for outcome in OUTCOMES:
        share = 100.0 * counts[outcome] / total
        if counts[outcome]:
            parts.append('<circle cx="21" cy="21" r="%s" fill="none" stroke="%s" stroke-width="6" '
                         'stroke-dasharray="%.2f %.2f" stroke-dashoffset="%.2f"><title>%s: %d</title></circle>'
                         % (radius, STATUS_COLOUR[outcome], share, circumference - share, offset, esc(outcome), counts[outcome]))
            offset -= share
    centre = '<text x="21" y="22.5" text-anchor="middle" font-size="7" font-weight="700">%s%%</text>' % pass_rate(counts)
    svg = ('<svg viewBox="0 0 42 42" width="240" height="240" role="img" aria-label="Outcome split">'
           '<circle cx="21" cy="21" r="%s" fill="none" stroke="#e0e0e0" stroke-width="6"/>%s%s</svg>' % (radius, "".join(parts), centre))
    legend = "".join('<span><i style="background:%s"></i>%s: %d</span>' % (STATUS_COLOUR[o], esc(o), counts[o]) for o in OUTCOMES)
    return svg + '<div class="legend">%s</div>' % legend


def stacked_bar(counts):
    total = counts["total"] or 1
    parts = "".join('<span style="width:%.2f%%;background:%s" title="%s: %d"></span>'
                    % (100.0 * counts[o] / total, STATUS_COLOUR[o], esc(o), counts[o]) for o in OUTCOMES if counts[o])
    return '<div class="bar" role="img" aria-label="Outcome split">%s</div>' % parts


def exit_check(plan, scenarios, effective, defects):
    criteria = plan.get("exitCriteria", {}) or {}
    summary = summarise(scenarios, effective)
    overall = summary["overall"]
    lines = []
    if not criteria:
        return [["No exit criteria defined", "Not met", "Define exit criteria in the plan."]]
    if "minPassRatePercent" in criteria:
        rate = pass_rate(overall)
        ok = rate >= float(criteria["minPassRatePercent"])
        lines.append(["Pass rate >= %s%%" % criteria["minPassRatePercent"], "Met" if ok else "Not met", "Actual %s%%" % rate])
    open_defects = [d for d in defects if d.get("status") == "Open"]
    for severity, limit in (criteria.get("maxOpenBySeverity") or {}).items():
        count = sum(1 for d in open_defects if d.get("severity") == severity)
        lines.append(["Open %s defects <= %s" % (severity, limit), "Met" if count <= int(limit) else "Not met", "Actual %d" % count])
    if criteria.get("allSmokePass"):
        smoke = [s for s in active_scenarios(scenarios) if s.get("smoke")]
        failing = [s["id"] for s in smoke if outcome_of(s["id"], effective) != "As Expected"]
        lines.append(["All smoke scenarios pass", "Met" if smoke and not failing else "Not met",
                      "Not passing: %s" % (", ".join(failing) or "none") if smoke else "No smoke scenarios defined"])
    if criteria.get("noPendingConfirmations"):
        pending = overall["Pending human confirmation"]
        lines.append(["No pending human confirmations", "Met" if not pending else "Not met", "Pending: %d" % pending])
    if criteria.get("allScenariosExecuted"):
        not_run = overall["Not Run"]
        lines.append(["All scenarios executed", "Met" if not not_run else "Not met", "Not run: %d" % not_run])
    return lines


def page(title, subtitle, nav, body):
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s</title><style>%s</style></head><body><header><h1>%s</h1><div class="meta">%s</div></header>'
            '<nav>%s</nav><main>%s</main><script>%s</script></body></html>'
            % (esc(title), CSS, esc(title), subtitle, nav, body, JS))


def _nav(plan, scenarios):
    items = ['<a href="index.html">Overview</a>']
    modules = [m for m in module_order(plan) if any(s["module"] == m for s in scenarios)]
    for m in modules:
        items.append('<a href="module-%s.html">%s</a>' % (safe_slug(m), esc(m)))
    if any(s["module"] == XM_MODULE for s in scenarios):
        items.append('<a href="module-%s.html">%s</a>' % (safe_slug(XM_MODULE), esc(XM_MODULE)))
    return "".join(items)


def _meta(project, run, generated):
    parts = ["Project: <b>%s</b>" % esc(project.name)]
    if run:
        parts += ["Run: <b>%d</b> (%s)" % (run["runNo"], esc(run.get("status"))),
                  "Environment: <b>%s</b>" % esc(run.get("environmentUrl")),
                  "Build: %s" % esc(run.get("buildVersion") or "n/a"),
                  "Executed by: %s" % esc(run.get("executedBy"))]
    parts.append("Generated: %s" % esc(generated))
    return " &nbsp;|&nbsp; ".join(parts)


def _evidence_links(project, run_no, paths):
    out = []
    for path in paths or []:
        full = project.dir / path
        if full.is_file():
            href = "../../" + Path(path).as_posix()
            if Path(path).suffix.lower() in (".png", ".jpg", ".jpeg", ".gif"):
                out.append('<a href="%s"><img class="thumb" src="%s" alt="Evidence %s"></a>' % (esc(href), esc(href), esc(Path(path).name)))
            else:
                out.append('<a href="%s">%s</a>' % (esc(href), esc(Path(path).name)))
        else:
            out.append(esc(path))
    return "<br>".join(out) or "None"


def _ol(items):
    return "<ol>%s</ol>" % "".join("<li>%s</li>" % esc(i) for i in items) if items else "None"


def _detail_cell(project, plan, scenario, result, run_no):
    r = result or {}
    stale = bool(result) and result.get("scenarioRevision") != scenario.get("revision", 1)
    steps = "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        esc(s.get("n")), esc(s.get("kind")), esc(s.get("role")), esc(s.get("action")),
        esc(("%s %s" % (s.get("target", ""), s.get("value", ""))).strip()), esc(s.get("expected"))) for s in scenario.get("steps", []))
    accounts = "<br>".join("%s: %s" % (esc(k), esc(v)) for k, v in scenario_accounts(plan, scenario).items())
    out = ['<div class="kv"><b>Accounts needed</b> %s</div>' % accounts,
           '<div class="kv"><b>Source</b> %s</div>' % esc(scenario.get("sourceRef")),
           '<div class="kv"><b>Covers</b> %s</div>' % esc(", ".join(scenario.get("covers", []))),
           '<div class="kv"><b>Review / approval</b> %s / %s</div>' % (esc((scenario.get("review") or {}).get("status", "Pending")),
                                                                      esc((scenario.get("approval") or {}).get("by", "Pending"))),
           "<h4>Preconditions</h4><pre>%s</pre>" % esc(scenario.get("preconditions")),
           "<h4>Data strategy</h4><pre>%s</pre>" % esc(scenario.get("dataStrategy")),
           "<h4>Test data</h4><pre>%s</pre>" % esc(scenario.get("testData")),
           "<h4>Gherkin</h4><pre>%s</pre>" % esc(scenario.get("gherkin")),
           "<h4>Structured steps</h4><table><tr><th>#</th><th>Kind</th><th>Role</th><th>Action</th><th>Target / value</th><th>Expected</th></tr>%s</table>" % steps,
           "<h4>Expected result</h4><pre>%s</pre>" % esc(scenario.get("expected"))]
    if result:
        out.append("<h4>Actual result (run %s, %s)</h4><pre>%s</pre>" % (esc(result.get("runNo")), esc(result.get("completedAt")), esc(r.get("actual"))))
        if stale:
            out.append('<div class="att red">This result is from an earlier revision of the scenario. Rerun recommended.</div>')
        out.append("<h4>Evidence excerpt (quoted from the page)</h4><blockquote>%s</blockquote>" % esc(r.get("evidenceExcerpt")))
        out.append("<h4>Action log</h4>%s" % _ol(r.get("actionLog")))
        if r.get("outcome") == "Issue":
            out.append('<div class="att red"><h4>Reproduction</h4><div class="kv"><b>Defect</b> %s</div>'
                       '<div class="kv"><b>Observed severity</b> %s</div><div class="kv"><b>Role / account</b> %s</div>'
                       '<div class="kv"><b>Environment</b> %s (build %s)</div><div class="kv"><b>Test data used</b> %s</div>%s</div>'
                       % (esc(r.get("defectRef")), esc(r.get("observedSeverity") or scenario.get("severity")), accounts,
                          esc(r.get("environmentUrl")), esc(r.get("buildVersion") or "n/a"), esc(r.get("testDataUsed")), _ol(r.get("reproSteps"))))
        if r.get("blockedReason"):
            out.append('<div class="att">Blocked: %s</div>' % esc(r["blockedReason"]))
        if r.get("pendingReason"):
            out.append('<div class="att">Awaiting human confirmation: %s</div>' % esc(r["pendingReason"]))
        if r.get("confirmation"):
            c = r["confirmation"]
            out.append('<div class="att green">Human confirmation by %s at %s: %s</div>' % (esc(c.get("by")), esc(c.get("at")), esc(c.get("note"))))
        out.append("<h4>Evidence</h4>%s" % _evidence_links(project, run_no, r.get("evidence")))
    return "".join(out)


def _module_page(project, plan, scenarios, runs, effective, defects, run, module_name, nav, generated):
    mine = [s for s in scenarios if s["module"] == module_name and s.get("status", "Active") != "Retired"]
    linked = []
    if module_name != XM_MODULE:
        linked = [s for s in scenarios if s["module"] == XM_MODULE and module_name in (s.get("modulesInvolved") or [])
                  and s.get("status", "Active") != "Retired"]
    counts = summarise(mine, effective)["overall"]
    this_run = {r["scenarioId"] for r in (run or {}).get("results", [])}
    roles = sorted({r for s in mine + linked for r in s.get("roles", [])})
    types = sorted({s["type"] for s in mine + linked})
    cards = "".join([card("Scenarios", counts["total"], "blue"), card("As Expected", counts["As Expected"], "ok"),
                     card("Issue", counts["Issue"], "bad"), card("Blocked", counts["Blocked"], "warn"),
                     card("Pending confirmation", counts["Pending human confirmation"], "warn"),
                     card("Not Run", counts["Not Run"]), card("Pass rate", "%s%%" % pass_rate(counts), "blue")])

    def options(values):
        return '<option value="">All</option>' + "".join('<option>%s</option>' % esc(v) for v in values)

    filters = ('<div class="filters" role="search"><label>Outcome <select id="f-outcome" onchange="applyFilters()">%s</select></label>'
               '<label>Type <select id="f-type" onchange="applyFilters()">%s</select></label>'
               '<label>Role <select id="f-role" onchange="applyFilters()">%s</select></label>'
               '<label>Priority <select id="f-priority" onchange="applyFilters()">%s</select></label>'
               '<label>Search <input id="f-text" oninput="applyFilters()" type="search"></label></div>'
               % (options(OUTCOMES), options(types), options(roles), options(["High", "Medium", "Low"])))

    def rows(items, is_linked=False):
        out = []
        for s in items:
            res = effective.get(s["id"])
            outcome = outcome_of(s["id"], effective)
            mark = " (this run)" if s["id"] in this_run else ""
            title = esc(s.get("title")) + (' <span class="sub">linked from <a href="module-%s.html">%s</a></span>' % (safe_slug(XM_MODULE), esc(XM_MODULE)) if is_linked else "")
            out.append('<tr class="srow" data-outcome="%s" data-type="%s" data-priority="%s" data-roles="%s">'
                       '<td><button class="toggle" aria-expanded="false" onclick="toggleRow(this)">+ %s</button></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s%s</td><td>%s</td></tr>'
                       % (esc(outcome), esc(s["type"]), esc(s["priority"]), esc("|".join(s.get("roles", []))), esc(s["id"]), title,
                          esc(s["type"]), esc(s["priority"]), esc(s["severity"]), esc(", ".join(s.get("roles", []))), badge(outcome),
                          esc(" - run %s%s" % (res["runNo"], mark) if res else ""), esc(res.get("defectRef", "") if res else "")))
            out.append('<tr class="detail"><td colspan="8">%s</td></tr>' % _detail_cell(project, plan, s, res, (res or {}).get("runNo")))
        return "".join(out)

    table = ('<table><thead><tr><th>ID</th><th>Title</th><th>Type</th><th>Priority</th><th>Severity</th><th>Roles</th>'
             '<th>Outcome</th><th>Defect</th></tr></thead><tbody>%s</tbody></table>' % (rows(mine) + rows(linked, True)))
    body = '<h2>%s</h2><div class="cards">%s</div>%s%s' % (esc(module_name), cards, filters, table)
    return page("UAT module: %s" % module_name, _meta(project, run, generated), nav, body)


def _index_page(project, plan, scenarios, runs, effective, defects, run, nav, generated):
    summary = summarise(scenarios, effective)
    overall = summary["overall"]
    run_no = run["runNo"] if run else None
    previous = summarise(scenarios, effective_results(runs, (run_no or 1) - 1))["overall"] if run_no and run_no > 1 else None
    this_run = {}
    for res in (run or {}).get("results", []):
        this_run[res["outcome"]] = this_run.get(res["outcome"], 0) + 1
    executed = overall["total"] - overall["Not Run"]
    cards = "".join([
        card("Active scenarios", overall["total"], "blue"),
        card("Executed", executed, "blue", "Recorded this run: %d" % sum(this_run.values())),
        card("As Expected", overall["As Expected"], "ok", delta_text(overall["As Expected"], previous and previous["As Expected"])),
        card("Issue", overall["Issue"], "bad", delta_text(overall["Issue"], previous and previous["Issue"])),
        card("Blocked", overall["Blocked"], "warn"),
        card("Pending confirmation", overall["Pending human confirmation"], "warn"),
        card("Not Run", overall["Not Run"], ""),
        card("Pass rate", "%s%%" % pass_rate(overall), "blue", "As Expected / all active"),
    ])

    module_rows = []
    for name in module_order(plan) + [m for m in sorted(summary["byModule"]) if m not in module_order(plan)]:
        if name not in summary["byModule"]:
            continue
        c = summary["byModule"][name]
        module_rows.append('<tr><td><a href="module-%s.html">%s</a></td><td>%s</td><td>%d</td>%s<td>%s%%</td></tr>'
                           % (safe_slug(name), esc(name), stacked_bar(c), c["total"],
                              "".join("<td>%d</td>" % c[o] for o in OUTCOMES), pass_rate(c)))
    module_table = ('<table><thead><tr><th>Module</th><th>Split</th><th>Total</th>%s<th>Pass %%</th></tr></thead><tbody>%s</tbody></table>'
                    % ("".join("<th>%s</th>" % esc(o) for o in OUTCOMES), "".join(module_rows)))

    type_rows = "".join('<tr><td>%s</td><td>%s</td><td>%d</td><td>%d</td><td>%d</td></tr>'
                        % (esc(t), stacked_bar(c), c["total"], c["As Expected"], c["Issue"]) for t, c in sorted(summary["byType"].items()))
    type_table = '<table><thead><tr><th>Type</th><th>Split</th><th>Total</th><th>As Expected</th><th>Issue</th></tr></thead><tbody>%s</tbody></table>' % type_rows

    coverage = requirement_coverage(plan, scenarios)
    reqs = plan.get("requirements", [])
    waived = [r for r in reqs if r.get("waived")]
    gaps = [r for r in reqs if not r.get("waived") and not coverage.get(r["id"])]
    covered = len(reqs) - len(gaps) - len(waived)
    pct = round(100.0 * (covered + len(waived)) / len(reqs), 1) if reqs else 0
    gap_rows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(r["id"]), esc(r.get("module")), esc(r.get("text"))) for r in gaps)
    coverage_html = ('<div class="cards">%s%s%s%s</div>%s' % (
        card("Requirements / rules", len(reqs), "blue"), card("Covered", covered, "ok"),
        card("Waived", len(waived), ""), card("Gaps", len(gaps), "bad" if gaps else "ok", "Coverage %s%%" % pct),
        ('<table><thead><tr><th>Uncovered</th><th>Module</th><th>Requirement / rule</th></tr></thead><tbody>%s</tbody></table>' % gap_rows) if gaps else ""))

    sev_rank = {s: i for i, s in enumerate(SEVERITIES)}
    by_id = {s["id"]: s for s in scenarios}
    issues = sorted([by_id[i] for i, r in effective.items() if r["outcome"] == "Issue" and i in by_id],
                    key=lambda s: (sev_rank.get(effective[s["id"]].get("observedSeverity") or s["severity"], 9), s["id"]))
    issue_rows = "".join('<tr><td><a href="module-%s.html">%s</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        safe_slug(s["module"]), esc(s["id"]), esc(s["module"]), esc(s["title"]),
        esc(effective[s["id"]].get("observedSeverity") or s["severity"]), esc(effective[s["id"]].get("defectRef")),
        esc(effective[s["id"]].get("actual", ""))[:200]) for s in issues)
    issue_html = ('<table><thead><tr><th>Scenario</th><th>Module</th><th>Title</th><th>Severity</th><th>Defect</th><th>Actual</th></tr></thead><tbody>%s</tbody></table>' % issue_rows
                  if issues else '<div class="att green">No open issues.</div>')

    attention = []
    pending = [s for s in scenarios if outcome_of(s["id"], effective) == "Pending human confirmation" and s.get("status", "Active") != "Retired"]
    blocked = [s for s in scenarios if outcome_of(s["id"], effective) == "Blocked" and s.get("status", "Active") != "Retired"]
    stale = [i for i, r in effective.items() if i in by_id and r.get("scenarioRevision") != by_id[i].get("revision", 1)]
    open_q = [q for q in plan.get("openQuestions", []) if q.get("status", "Open") == "Open"]
    if pending:
        attention.append('<div class="att">%d awaiting human confirmation (e.g. email received?): %s</div>' % (len(pending), esc(", ".join(s["id"] for s in pending))))
    if blocked:
        attention.append('<div class="att">%d blocked: %s</div>' % (len(blocked), esc(", ".join(s["id"] for s in blocked))))
    if overall["Not Run"]:
        attention.append('<div class="att">%d scenarios not yet run.</div>' % overall["Not Run"])
    if stale:
        attention.append('<div class="att red">%d results are stale (scenario edited after the run): %s</div>' % (len(stale), esc(", ".join(sorted(stale)))))
    if open_q:
        attention.append('<div class="att">%d open question(s) in the plan.</div>' % len(open_q))
    if not attention:
        attention.append('<div class="att green">Nothing needs attention.</div>')

    exit_rows = "".join('<tr><td>%s</td><td>%s</td><td>%s</td></tr>' % (esc(c), '<span class="badge %s">%s</span>' % ("ok" if r == "Met" else "bad", esc(r)), esc(d))
                        for c, r, d in exit_check(plan, scenarios, effective, project.defects()))
    exit_html = '<table><thead><tr><th>Exit criterion</th><th>Result</th><th>Detail</th></tr></thead><tbody>%s</tbody></table>' % exit_rows
    entry = ""
    if run and run.get("entryChecklist"):
        entry = "<h2>Entry criteria (confirmed at start of run)</h2><ul>%s</ul>" % "".join(
            "<li>%s</li>" % esc(i) for i in run["entryChecklist"])

    body = ('<h2>Overview</h2><div class="cards">%s</div>'
            '<div class="grid"><div class="panel">%s</div><div><h2 style="margin-top:0">By module</h2>%s</div></div>'
            '<h2>Needs your attention</h2>%s<h2>Open issues</h2>%s<h2>Requirement and rule coverage</h2>%s'
            '<h2>By scenario type</h2>%s<h2>Exit criteria</h2>%s%s'
            % (cards, donut(overall), module_table, "".join(attention), issue_html, coverage_html, type_table, exit_html, entry))
    return page("UAT dashboard - %s" % project.name, _meta(project, run, generated), nav, body)


def build_reports(project, run_no=None):
    runs = project.runs()
    if not runs:
        raise ValueError("No runs recorded yet.")
    run_no = run_no or latest_run_no(runs)
    run = find_run(runs, run_no)
    plan, scenarios, defects = project.plan(), project.scenarios(), project.defects()
    effective = effective_results(runs, run_no)
    generated = now_iso()
    out_dir = project.reports_dir / project.run_dir_name(run_no)
    out_dir.mkdir(parents=True, exist_ok=True)
    nav = _nav(plan, scenarios)
    written = []
    index = out_dir / "index.html"
    index.write_text(_index_page(project, plan, scenarios, runs, effective, defects, run, nav, generated), encoding="utf-8")
    written.append(index)
    module_names = {s["module"] for s in scenarios}
    for name in sorted(module_names):
        path = out_dir / ("module-%s.html" % safe_slug(name))
        path.write_text(_module_page(project, plan, scenarios, runs, effective, defects, run, name, nav, generated), encoding="utf-8")
        written.append(path)
    return written
