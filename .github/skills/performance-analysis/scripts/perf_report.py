"""Self-contained HTML dashboard and Markdown report (inline CSS/JS/SVG, no external resources, offline).

Everything that comes from the analysed application, evidence or the agents is treated as untrusted
and HTML-escaped.
"""
import html

from perf_core import (CONFIDENCE_LEVELS, IMPACT_LEVELS, active_findings, improvement_pct,
                       impact_level, measurements_for, missing_inputs, now_iso, priority_score, ranked,
                       stack_status, summarise, what_to_measure)

IMPACT_COLOUR = {"High": "#b71c1c", "Medium": "#9a5b00", "Low": "#1d70b8"}
CONF_COLOUR = {"Measured": "#1b5e20", "Confirmed-in-code": "#0b4f8a", "Suspected-needs-measurement": "#5a5a5a"}
CONF_SHORT = {"Measured": "Measured", "Confirmed-in-code": "Confirmed in code",
              "Suspected-needs-measurement": "Suspected - needs measurement"}
IMPACT_LETTER = {"High": "H", "Medium": "M", "Low": "L"}

HONEST_LIMITS = [
    "This is static analysis. It reads code, SQL and the evidence you supplied; it did not run the application or "
    "connect to a database.",
    "Static analysis cannot prove runtime performance. A finding shows a mechanism that is known to be costly under "
    "the stated conditions, not that this journey is slow today.",
    "Impact levels are Estimated. They are not measurements and carry no timings. Only values you measured and "
    "recorded (labelled Measured, with source and date) are measurements.",
    "Index recommendations come from comparing queries with the DDL in the codebase. The live database may differ; "
    "check the live index list and statistics before changing anything.",
    "Measure before and after every change, on representative data, and retest the paths listed under each "
    "finding's risk.",
    "Recommendations follow the documented best practice for the detected stack and version. Confirm they apply to "
    "your exact version and hosting.",
]

CSS = """
:root{--bad:#b71c1c;--warn:#9a5b00;--blue:#1d70b8;--ok:#1b5e20;--none:#5a5a5a;--ink:#1d1d1b;--bg:#f3f2f1;--card:#fff;--line:#d0d0d0}
*{box-sizing:border-box}body{font-family:Segoe UI,Arial,sans-serif;margin:0;background:var(--bg);color:var(--ink);line-height:1.45}
header{background:#0b0c0c;color:#fff;padding:16px 28px}header h1{margin:0;font-size:22px}header .meta{font-size:13px;color:#ddd;margin-top:6px}
nav{background:var(--blue);padding:8px 28px}nav a{color:#fff;margin-right:18px;font-size:14px}
a:focus,button:focus,summary:focus,select:focus,input:focus{outline:3px solid #ffdd00;outline-offset:1px}
main{padding:20px 28px;max-width:1500px;margin:auto}h2{margin:28px 0 10px;font-size:18px;border-bottom:3px solid var(--blue);padding-bottom:4px}
h3{font-size:15px;margin:14px 0 4px}
.cards{display:flex;flex-wrap:wrap;gap:12px}.card{background:var(--card);border:1px solid var(--line);border-top:5px solid var(--none);border-radius:4px;padding:12px 16px;min-width:150px;flex:1}
.card .n{font-size:30px;font-weight:700}.card .l{font-size:13px;color:#333}.card .d{font-size:12px;color:#444;margin-top:2px}
.card.High{border-top-color:var(--bad)}.card.Medium{border-top-color:var(--warn)}.card.Low,.card.blue{border-top-color:var(--blue)}.card.ok{border-top-color:var(--ok)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:14px;margin-bottom:12px}
table{border-collapse:collapse;width:100%;background:var(--card);font-size:13px}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:#1f3864;color:#fff}tr:nth-child(even) td{background:#fafafa}
.badge{display:inline-block;padding:2px 8px;border-radius:10px;color:#fff;font-size:12px;font-weight:600;white-space:nowrap}
.badge.High{background:var(--bad)}.badge.Medium{background:var(--warn)}.badge.Low{background:var(--blue)}
.badge.Measured{background:#1b5e20}.badge.Confirmed-in-code{background:#0b4f8a}.badge.Suspected-needs-measurement{background:#5a5a5a}
.badge.status{background:#444}.badge.Approved{background:var(--ok)}.badge.ChangesRequested{background:var(--bad)}.badge.NotReviewed{background:#777}
.note{border-left:5px solid var(--warn);background:#fff8e1;padding:8px 12px;margin:6px 0}.note.limits{border-color:var(--bad);background:#fdecea}
.bar{display:inline-block;height:12px;background:var(--blue);vertical-align:middle;border-radius:2px}
pre{white-space:pre-wrap;word-break:break-word;background:#f6f6f6;border:1px solid var(--line);padding:8px;margin:4px 0;font-family:Consolas,monospace;font-size:12.5px}
.ba{display:grid;grid-template-columns:1fr 1fr;gap:10px}.ba h4{margin:0 0 2px;font-size:13px}
details.fcard{background:var(--card);border:1px solid var(--line);border-left:6px solid var(--none);border-radius:4px;margin:8px 0}
details.fcard.High{border-left-color:var(--bad)}details.fcard.Medium{border-left-color:var(--warn)}details.fcard.Low{border-left-color:var(--blue)}
details.fcard>summary{cursor:pointer;padding:10px 12px;font-weight:600}details.fcard .body{padding:4px 16px 14px}
.kv b{display:inline-block;min-width:150px}.filters{display:flex;flex-wrap:wrap;gap:10px;margin:10px 0}.filters select,.filters input{padding:6px;border:1px solid #666;border-radius:3px}
.legend span{display:inline-block;margin-right:14px;font-size:13px}.legend i{display:inline-block;width:12px;height:12px;margin-right:4px;vertical-align:middle}
svg text{font-family:Segoe UI,Arial,sans-serif}.svgwrap{overflow-x:auto;background:#fff;border:1px solid var(--line);padding:8px}
.sub{font-size:12px;color:#444}
@media print{nav,.filters,button{display:none}details.fcard>.body{display:block}body{background:#fff}header{background:#fff;color:#000;border-bottom:2px solid #000}header .meta{color:#000}.panel,details.fcard{break-inside:avoid}}
"""

JS = """
function applyFilters(){
 var v=function(id){return document.getElementById(id).value;};
 var f={i:v('f-impact'),c:v('f-conf'),g:v('f-cat'),s:v('f-status'),q:(v('f-text')||'').toLowerCase()};
 var shown=0;
 document.querySelectorAll('details.fcard').forEach(function(d){
  var ok=(!f.i||d.dataset.impact===f.i)&&(!f.c||d.dataset.conf===f.c)&&(!f.g||d.dataset.cat===f.g)&&(!f.s||d.dataset.status===f.s)&&(!f.q||d.textContent.toLowerCase().indexOf(f.q)>=0);
  d.style.display=ok?'':'none';if(ok){shown++;}
 });
 document.getElementById('f-count').textContent=shown+' shown';
}
function expandAll(open){document.querySelectorAll('details.fcard').forEach(function(d){if(d.style.display!=='none'){d.open=open;}});}
function openHash(){var h=decodeURIComponent((location.hash||'').slice(1));if(!h){return;}var d=document.getElementById(h);if(d&&d.tagName==='DETAILS'){d.open=true;d.scrollIntoView();}}
window.addEventListener('hashchange',openHash);
window.addEventListener('beforeprint',function(){document.querySelectorAll('details.fcard').forEach(function(d){d.dataset.was=d.open?'1':'0';d.open=true;});});
window.addEventListener('afterprint',function(){document.querySelectorAll('details.fcard').forEach(function(d){d.open=d.dataset.was==='1';});});
document.addEventListener('DOMContentLoaded',function(){if(document.getElementById('f-count')){applyFilters();}openHash();});
"""


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def short(text, size):
    text = "" if text is None else str(text)
    return text if len(text) <= size else text[:size - 1] + "\u2026"


def impact_badge(level):
    return '<span class="badge %s">%s impact (estimated)</span>' % (esc(level), esc(level))


def conf_badge(conf):
    return '<span class="badge %s">%s</span>' % (esc(conf), esc(CONF_SHORT.get(conf, conf)))


def review_badge(finding):
    state = (finding.get("review") or {}).get("status") or "NotReviewed"
    label = {"Approved": "Review: Approved", "ChangesRequested": "Review: Changes requested",
             "NotReviewed": "Review: not yet reviewed"}[state]
    return '<span class="badge %s">%s</span>' % (esc(state), esc(label))


def ref_text(ref):
    if not isinstance(ref, dict):
        return ""
    return "%s :: %s (lines %s)" % (ref.get("path", ""), ref.get("symbol", ""), ref.get("lines", ""))


# ---------------------------------------------------------------- data

class Num(float):
    """Float that prints without a trailing .0 (501 not 501.0) in reports."""

    def __str__(self):
        return format(float(self), ".12g")

    __repr__ = __str__


class ReportData:
    def __init__(self, project):
        self.project = project
        self.context = project.context()
        self.callpaths = project.callpaths()
        self.findings = project.findings()
        self.measurements = [dict(m, before=Num(m["before"]),
                                  after=Num(m["after"]) if m.get("after") is not None else None)
                             for m in project.measurements()]
        self.changelog = project.changelog()
        self.active = active_findings(self.findings)
        self.ranked = ranked(self.active)
        self.counts = summarise(self.findings)
        self.missing = missing_inputs(self.context, self.callpaths, self.findings)
        self.measure_first = what_to_measure(self.findings)
        self.stack = stack_status(self.context)
        self.generated = now_iso()
        self.hop_findings = {}
        for finding in self.active:
            for hop_id in finding.get("callPathHopIds", []) or []:
                self.hop_findings.setdefault(hop_id, []).append(finding)

    def scope_text(self):
        scope = self.context.get("scope") or {}
        parts = []
        if scope.get("journeys"):
            parts.append("; ".join(scope["journeys"]))
        if scope.get("generalScan"):
            parts.append("General scan")
        if scope.get("description"):
            parts.append(scope["description"])
        return " | ".join(parts) or "Not recorded"

    def stack_text(self):
        items = self.context.get("stackDetected", []) or []
        if not items:
            return "Unknown (generic patterns only)"
        return "; ".join("%s%s [%s]" % (i.get("name", ""), (" " + i["version"]) if i.get("version") else "",
                                        i.get("confidence", "")) for i in items)


# ---------------------------------------------------------------- SVG

def svg_matrix(data):
    """Impact (rows) by effort (columns) matrix with finding chips; links to the finding cards."""
    left, top, cw, ch = 124, 34, 236, 118
    width, height = left + 3 * cw + 8, top + 3 * ch + 8
    cells = {(i, e): [] for i in IMPACT_LEVELS for e in ("S", "M", "L")}
    for finding in data.ranked:
        cells[(impact_level(finding), finding.get("effort"))].append(finding)
    quick = {("High", "S"), ("Medium", "S"), ("High", "M")}
    out = ['<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="mt md" width="%d" height="%d" '
           'viewBox="0 0 %d %d">' % (width, height, width, height),
           '<title id="mt">Quick-wins matrix: estimated impact against effort</title>',
           '<desc id="md">Rows are estimated impact High, Medium, Low. Columns are effort Small, Medium, Large. '
           'Each chip is a finding id. Green cells are quick wins.</desc>']
    for col, label in enumerate(("Effort S (small)", "Effort M (medium)", "Effort L (large)")):
        out.append('<text x="%d" y="22" font-size="13" font-weight="700" text-anchor="middle">%s</text>' %
                   (left + col * cw + cw // 2, esc(label)))
    for row, level in enumerate(IMPACT_LEVELS):
        y = top + row * ch
        out.append('<text x="%d" y="%d" font-size="13" font-weight="700" text-anchor="end">%s impact</text>' %
                   (left - 8, y + ch // 2 + 4, esc(level)))
        for col, effort in enumerate(("S", "M", "L")):
            x = left + col * cw
            is_quick = (level, effort) in quick
            fill = "#e8f5e9" if is_quick else ("#f1f1f1" if (level, effort) == ("Low", "L") else "#ffffff")
            out.append('<rect x="%d" y="%d" width="%d" height="%d" fill="%s" stroke="#999"/>' %
                       (x, y, cw, ch, fill))
            caption = "Quick win" if is_quick else ("Deprioritise" if (level, effort) == ("Low", "L") else "")
            if caption:
                out.append('<text x="%d" y="%d" font-size="11" fill="#333" text-anchor="end">%s</text>' %
                           (x + cw - 6, y + ch - 6, caption))
            items = cells[(level, effort)]
            per_row, max_rows = 3, 4
            for index, finding in enumerate(items[:per_row * max_rows - (1 if len(items) > per_row * max_rows else 0)]):
                cx = x + 8 + (index % per_row) * 74
                cy = y + 8 + (index // per_row) * 22
                out.append('<a href="findings.html#%s"><rect x="%d" y="%d" width="68" height="18" rx="9" fill="%s"/>'
                           '<text x="%d" y="%d" font-size="11" font-weight="700" fill="#fff" text-anchor="middle">'
                           '%s %s</text><title>%s: %s</title></a>' %
                           (esc(finding["id"]), cx, cy, IMPACT_COLOUR[level], cx + 34, cy + 13, esc(finding["id"]),
                            IMPACT_LETTER[level], esc(finding["id"]), esc(short(finding["title"], 80))))
            if len(items) > per_row * max_rows:
                index = per_row * max_rows - 1
                out.append('<text x="%d" y="%d" font-size="11">+%d more</text>' %
                           (x + 8 + (index % per_row) * 74, y + 8 + (index // per_row) * 22 + 13,
                            len(items) - index))
    out.append("</svg>")
    return "".join(out)


def svg_callpath(callpath, data, idx=0):
    hops = callpath.get("hops", [])
    per_row, bw, bh, gx, gy = 4, 210, 92, 46, 44
    rows = (len(hops) + per_row - 1) // per_row
    cols = min(per_row, len(hops)) or 1
    width, height = 16 + cols * bw + (cols - 1) * gx + 16, 16 + rows * bh + (rows - 1) * gy + 16
    out = ['<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="cpt%d cpd%d" width="%d" height="%d" '
           'viewBox="0 0 %d %d">' % (idx, idx, width, height, width, height),
           '<defs><marker id="arr%d" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
           '<path d="M0,0 L8,4 L0,8 z" fill="#444"/></marker></defs>' % idx,
           '<title id="cpt%d">Call path: %s</title>' % (idx, esc(callpath["journey"])),
           '<desc id="cpd%d">%s</desc>' % (idx, esc(" then ".join(
               "%s (%s)" % (h["name"], h["layer"]) for h in hops)))]
    positions = []
    for index, hop in enumerate(hops):
        positions.append((16 + (index % per_row) * (bw + gx), 16 + (index // per_row) * (bh + gy)))
    for index in range(len(hops) - 1):
        x1, y1 = positions[index]
        x2, y2 = positions[index + 1]
        if y1 == y2:
            out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#444" stroke-width="2" '
                       'marker-end="url(#arr%d)"/>' % (x1 + bw, y1 + bh // 2, x2 - 1, y2 + bh // 2, idx))
        else:
            mid = y1 + bh + gy // 2
            out.append('<path d="M%d,%d V%d H%d V%d" fill="none" stroke="#444" stroke-width="2" '
                       'marker-end="url(#arr%d)"/>' % (x1 + bw // 2, y1 + bh, mid, x2 + bw // 2, y2 - 1, idx))
    for hop, (x, y) in zip(hops, positions):
        linked = data.hop_findings.get(hop["id"], [])
        worst = None
        for level in IMPACT_LEVELS:
            if any(impact_level(f) == level for f in linked):
                worst = level
                break
        colour = IMPACT_COLOUR.get(worst, "#5a5a5a")
        label = "%d %s" % (len(linked), IMPACT_LETTER[worst]) if worst else "0"
        out.append('<g><title>%s | %s | %s | findings: %s</title>' % (
            esc(hop["name"]), esc(hop["layer"]), esc(ref_text(hop.get("sourceRef"))),
            esc(", ".join(f["id"] for f in linked) or "none")))
        out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="4" fill="#fff" stroke="%s" stroke-width="2"/>' %
                   (x, y, bw, bh, colour))
        out.append('<rect x="%d" y="%d" width="%d" height="20" rx="4" fill="#1f3864"/>' % (x, y, bw))
        out.append('<text x="%d" y="%d" font-size="11" font-weight="700" fill="#fff">%s \u00b7 %s</text>' %
                   (x + 8, y + 14, esc(hop["id"]), esc(hop["layer"])))
        out.append('<text x="%d" y="%d" font-size="12" font-weight="600">%s</text>' %
                   (x + 8, y + 42, esc(short(hop["name"], 30))))
        out.append('<text x="%d" y="%d" font-size="10.5" fill="#333">%s</text>' %
                   (x + 8, y + 60, esc(short(hop.get("sourceRef", {}).get("symbol", ""), 34))))
        out.append('<text x="%d" y="%d" font-size="10.5" fill="#333">%s</text>' %
                   (x + 8, y + 78, esc(short("lines " + str(hop.get("sourceRef", {}).get("lines", "")), 34))))
        out.append('<rect x="%d" y="%d" width="46" height="20" rx="10" fill="%s"/>' % (x + bw - 52, y + bh - 28,
                                                                                         colour))
        out.append('<text x="%d" y="%d" font-size="12" font-weight="700" fill="#fff" text-anchor="middle">%s</text>'
                   % (x + bw - 29, y + bh - 14, esc(label)))
        out.append("</g>")
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------- HTML

def page(title, body, data, active_nav):
    nav = [("index.html", "Dashboard"), ("findings.html", "All findings")]
    links = "".join('<a href="%s"%s>%s</a>' % (href, ' aria-current="page"' if href == active_nav else "", label)
                    for href, label in nav)
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            "<title>%s</title><style>%s</style></head><body>"
            "<header><h1>%s</h1><div class=\"meta\">Project: %s &middot; Scope: %s &middot; Stack: %s<br>"
            "Generated %s &middot; Operator: %s</div></header><nav aria-label=\"Report pages\">%s</nav>"
            "<main id=\"main\">%s</main><script>%s</script></body></html>\n" %
            (esc(title), CSS, esc(title), esc(data.project.name), esc(data.scope_text()), esc(data.stack_text()),
             esc(data.generated), esc(data.context.get("operator")), links, body, JS))


def kpi(value, label, detail="", cls=""):
    return '<div class="card %s"><div class="n">%s</div><div class="l">%s</div><div class="d">%s</div></div>' % (
        esc(cls), esc(value), esc(label), esc(detail))


def finding_row(rank, finding):
    return ('<tr><td>%d</td><td><a href="findings.html#%s">%s</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>'
            '<td>%s</td><td>%.3f</td></tr>' % (
                rank, esc(finding["id"]), esc(finding["id"]), esc(finding["title"]), esc(finding["journey"]),
                impact_badge(impact_level(finding)), conf_badge(finding["confidence"]), esc(finding["effort"]),
                priority_score(finding)))


def render_index(data):
    counts = data.counts
    body = ['<div class="note limits" role="note"><b>Read this first.</b> %s %s</div>' %
            (esc(HONEST_LIMITS[1]), esc(HONEST_LIMITS[2]))]
    body.append("<h2 id=\"kpis\">Summary</h2><div class=\"cards\">")
    body.append(kpi(counts["total"], "Active findings", "%d retired, %d fixed" % (counts["retired"], counts["fixed"]),
                    "blue"))
    for level in IMPACT_LEVELS:
        body.append(kpi(counts["byImpact"][level], "%s impact" % level, "estimated, not measured", level))
    body.append(kpi(counts["quickWins"], "Quick wins", "High/Medium impact, small effort", "ok"))
    body.append("</div><div class=\"cards\" style=\"margin-top:12px\">")
    for conf in CONFIDENCE_LEVELS:
        body.append(kpi(counts["byConfidence"][conf], CONF_SHORT[conf], "", "blue"))
    body.append(kpi("%s%%" % counts["reviewedPct"], "Independently reviewed",
                    "%d approved, %d changes requested, %d not reviewed" % (
                        counts["review"]["Approved"], counts["review"]["ChangesRequested"],
                        counts["review"]["NotReviewed"]), "ok"))
    body.append(kpi(len(data.measurements), "Measurements recorded", "developer-provided", "ok"))
    body.append("</div>")

    body.append("<h2 id=\"matrix\">Prioritised quick-wins matrix</h2><div class=\"panel\"><div class=\"svgwrap\">%s</div>"
                "<p class=\"sub\">Impact is an estimate. Effort S = hours to a day, M = a few days, L = a sprint or "
                "more. Priority score = impact weight &times; (1 / effort weight) &times; confidence weight; see "
                "finding-schema-and-scoring.md.</p></div>" % svg_matrix(data))

    body.append("<h2 id=\"top\">Top findings by priority</h2>")
    if data.ranked:
        body.append("<table><thead><tr><th>#</th><th>ID</th><th>Title</th><th>Journey</th><th>Impact</th>"
                    "<th>Confidence</th><th>Effort</th><th>Score</th></tr></thead><tbody>")
        for rank, finding in enumerate(data.ranked[:10], 1):
            body.append(finding_row(rank, finding))
        body.append("</tbody></table><p><a href=\"findings.html\">All %d findings with before/after, "
                    "trade-offs and risk</a></p>" % counts["total"])
    else:
        body.append("<p>No active findings recorded yet.</p>")

    body.append("<h2 id=\"callpaths\">Call paths</h2><p class=\"sub\">Badge on each hop: number of active findings and "
                "the worst estimated impact (H/M/L). Grey 0 = none recorded for that hop (not proof the hop is "
                "fast).</p><div class=\"legend\"><span><i style=\"background:#b71c1c\"></i>High</span>"
                "<span><i style=\"background:#9a5b00\"></i>Medium</span><span><i style=\"background:#1d70b8\"></i>"
                "Low</span><span><i style=\"background:#5a5a5a\"></i>No findings</span></div>")
    if not data.callpaths:
        scan = (data.context.get("scope") or {}).get("generalScan")
        body.append("<p>%s</p>" % ("General scan: no journey call path was traced; findings are not tied to a hop."
                                   if scan else "No call path saved yet."))
    for cp_index, callpath in enumerate(data.callpaths):
        body.append("<div class=\"panel\"><h3>%s</h3>" % esc(callpath["journey"]))
        if callpath.get("summary"):
            body.append("<p>%s</p>" % esc(callpath["summary"]))
        jr = callpath.get("journeyReview")
        if jr:
            body.append("<p>Call-path review: %s by %s%s</p>" % (esc(jr.get("status")), esc(jr.get("by")),
                                                                   (" - " + esc(jr["notes"])) if jr.get("notes")
                                                                   else ""))
        body.append("<div class=\"svgwrap\">%s</div>" % svg_callpath(callpath, data, cp_index))
        body.append("<table><thead><tr><th>Hop</th><th>Layer</th><th>Name</th><th>Source</th><th>Evidence</th>"
                    "<th>Findings</th></tr></thead><tbody>")
        for hop in callpath["hops"]:
            linked = data.hop_findings.get(hop["id"], [])
            body.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                esc(hop["id"]), esc(hop["layer"]), esc(hop["name"]), esc(ref_text(hop.get("sourceRef"))),
                esc(hop.get("evidence")), " ".join('<a href="findings.html#%s">%s</a>' % (esc(f["id"]), esc(f["id"]))
                                                   for f in linked) or "-"))
        body.append("</tbody></table></div>")

    body.append("<h2 id=\"categories\">By category</h2>")
    if counts["byCategory"]:
        peak = max(counts["byCategory"].values())
        body.append("<table><thead><tr><th>Category</th><th>Active findings</th><th></th></tr></thead><tbody>")
        for category, number in counts["byCategory"].items():
            body.append("<tr><td>%s</td><td>%d</td><td><span class=\"bar\" style=\"width:%dpx\"></span></td></tr>" %
                        (esc(category), number, int(220.0 * number / peak)))
        body.append("</tbody></table>")
    else:
        body.append("<p>No findings yet.</p>")

    body.append("<h2 id=\"measure\">What to measure first</h2><p class=\"sub\">Ordered by the best priority score "
                "of the findings each measurement would confirm. Record results with "
                "<code>record-measurement</code> so the finding can be labelled Measured.</p>")
    if data.measure_first:
        body.append("<ol>")
        for item in data.measure_first:
            body.append("<li>%s <span class=\"sub\">(confirms %s)</span></li>" % (
                esc(item["howToConfirm"]), esc(", ".join(item["findingIds"]))))
        body.append("</ol>")
    else:
        body.append("<p>Nothing outstanding: every active finding has a measurement, or there are no findings.</p>")

    body.append("<h2 id=\"inputs\">Assumptions and missing inputs</h2><div class=\"panel\">")
    ctx = data.context
    body.append("<div class=\"kv\"><b>Stack</b> %s<br><b>Environment</b> %s<br><b>Symptoms</b> %s<br>"
                "<b>Data volumes</b> %s<br><b>Evidence supplied</b> %s</div>" % (
                    esc(data.stack_text()), esc(ctx.get("environment") or "not provided"),
                    esc("; ".join(ctx.get("symptoms", [])) or "none provided"),
                    esc("; ".join("%s = %s" % (v.get("name"), v.get("value")) for v in ctx.get("dataVolumes", []))
                        or "none provided"),
                    esc("; ".join("%s (%s)" % (e.get("name"), e.get("type")) for e in ctx.get("evidence", []))
                        or "none")))
    if data.stack == "Unknown":
        body.append("<div class=\"note\">The stack could not be identified, so only the generic pack was used. "
                    "Findings are labelled lower confidence.</div>")
    if data.missing:
        body.append("<h3>Missing inputs</h3><ul>%s</ul>" % "".join(
            "<li><b>%s</b> &ndash; %s</li>" % (esc(m["item"]), esc(m["why"])) for m in data.missing))
    else:
        body.append("<p>No missing inputs detected.</p>")
    body.append("</div>")

    body.append("<h2 id=\"measurements\">Measurements recorded</h2>")
    if data.measurements:
        body.append("<table><thead><tr><th>ID</th><th>Finding</th><th>Metric</th><th>Before</th><th>After</th>"
                    "<th>Change</th><th>Source</th><th>Measured on</th><th>Environment</th></tr></thead><tbody>")
        for m in data.measurements:
            pct = improvement_pct(m)
            body.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s %s</td><td>%s</td><td>%s</td><td>%s</td>"
                        "<td>%s</td><td>%s</td></tr>" % (
                            esc(m["id"]), esc(m["findingId"]), esc(m["metric"]), esc(m["before"]), esc(m["unit"]),
                            esc(m.get("after") if m.get("after") is not None else "-"),
                            esc("%.1f%% lower" % pct if pct is not None and pct >= 0 else
                                ("%.1f%% higher" % -pct if pct is not None else "-")),
                            esc(m["source"]), esc(m["measuredOn"]), esc(m.get("environment", ""))))
        body.append("</tbody></table><p class=\"sub\">Values are as provided by the developer; the change column "
                    "is derived arithmetic.</p>")
    else:
        body.append("<p>None recorded. Every impact in this report is an estimate.</p>")

    body.append("<h2 id=\"limits\">Honest limits</h2><div class=\"note limits\"><ul>%s</ul></div>" %
                "".join("<li>%s</li>" % esc(t) for t in HONEST_LIMITS))
    return page("Performance analysis: %s" % data.project.name, "".join(body), data, "index.html")


def code_block(label, text):
    if not str(text or "").strip():
        return ""
    return "<h4>%s</h4><pre>%s</pre>" % (esc(label), esc(text))


def render_card(finding, data):
    impact = finding["estimatedImpact"]
    rec = finding["recommendation"]
    measured = measurements_for(data.measurements, finding["id"])
    parts = ['<details class="fcard %s" id="%s" data-impact="%s" data-conf="%s" data-cat="%s" data-status="%s">' % (
        esc(impact_level(finding)), esc(finding["id"]), esc(impact_level(finding)), esc(finding["confidence"]),
        esc(finding["category"]), esc(finding.get("status", "Active")))]
    parts.append("<summary>%s &ndash; %s &nbsp; %s %s %s <span class=\"badge status\">Effort %s</span> "
                 "<span class=\"badge status\">Score %.3f</span> %s</summary><div class=\"body\">" % (
                     esc(finding["id"]), esc(finding["title"]), impact_badge(impact_level(finding)),
                     conf_badge(finding["confidence"]), "", esc(finding["effort"]), priority_score(finding),
                     review_badge(finding)))
    if finding.get("status", "Active") != "Active":
        parts.append('<div class="note">Status: %s &ndash; %s</div>' % (esc(finding["status"]),
                                                                        esc(finding.get("statusReason"))))
    parts.append("<div class=\"kv\"><b>Journey</b> %s<br><b>Category</b> %s<br><b>Anti-pattern</b> %s<br>"
                 "<b>Stack pack</b> %s<br><b>Call-path hops</b> %s<br><b>Source</b> %s</div>" % (
                     esc(finding["journey"]), esc(finding["category"]), esc(finding["antiPattern"]),
                     esc(finding["stackPack"]), esc(", ".join(finding.get("callPathHopIds", [])) or "-"),
                     esc(ref_text(finding["sourceRef"]))))
    parts.append(code_block("Code or SQL as found (quoted)", finding["excerpt"]))
    parts.append("<h3>Mechanism</h3><p>%s</p><h3>Trigger</h3><p>%s</p>" % (esc(finding["mechanism"]),
                                                                          esc(finding["trigger"])))
    parts.append("<h3>Estimated impact <span class=\"sub\">(estimate, not a measurement)</span></h3>"
                 "<p><b>%s</b> &ndash; %s<br>%s</p>" % (esc(impact["level"]), esc(impact["basis"]),
                                                       esc(impact["magnitudeNote"])))
    if measured:
        parts.append("<h3>Measured (developer-provided)</h3><ul>")
        for m in measured:
            pct = improvement_pct(m)
            parts.append("<li>%s: before %s %s%s &ndash; source: %s, %s%s</li>" % (
                esc(m["metric"]), esc(m["before"]), esc(m["unit"]),
                (", after %s %s (%.1f%% change)" % (esc(m["after"]), esc(m["unit"]), -pct)) if pct is not None
                else "", esc(m["source"]), esc(m["measuredOn"]),
                (" &ndash; " + esc(m["notes"])) if m.get("notes") else ""))
        parts.append("</ul>")
    parts.append("<h3>How to confirm</h3><p>%s</p>" % esc(finding["howToConfirm"]))
    parts.append("<h3>Recommendation</h3><p>%s</p><ol>%s</ol>" % (
        esc(rec["summary"]), "".join("<li>%s</li>" % esc(s) for s in rec["steps"])))
    if str(rec.get("before", "")).strip() or str(rec.get("after", "")).strip():
        parts.append('<div class="ba"><div>%s</div><div>%s</div></div>' % (
            code_block("Before", rec.get("before")), code_block("After", rec.get("after"))))
    parts.append("<p><b>Guidance:</b> %s</p>" % esc(rec.get("docsRef")))
    parts.append("<h3>Trade-offs</h3><p>%s</p><h3>Risk and what to retest</h3><p>%s</p>" % (
        esc(finding["tradeoffs"]), esc(finding["risk"])))
    review = finding.get("review")
    if review:
        parts.append("<p class=\"sub\">Review: %s by %s on %s%s</p>" % (
            esc(review.get("status")), esc(review.get("by")), esc(review.get("at")),
            (" &ndash; " + esc(review["notes"])) if review.get("notes") else ""))
    if finding.get("revisionLog"):
        parts.append("<p class=\"sub\">Revisions: %s</p>" % esc("; ".join(
            "r%s %s by %s" % (r.get("rev"), r.get("at"), r.get("by")) for r in finding["revisionLog"])))
    parts.append("</div></details>")
    return "".join(parts)


def render_findings(data):
    categories = sorted({f["category"] for f in data.findings})
    body = ['<div class="note limits" role="note">%s</div>' % esc(HONEST_LIMITS[2]),
            "<h2>All findings (%d)</h2>" % len(data.findings),
            '<div class="filters"><label>Impact <select id="f-impact" onchange="applyFilters()"><option value="">All'
            "</option>%s</select></label>" % "".join('<option>%s</option>' % l for l in IMPACT_LEVELS),
            '<label>Confidence <select id="f-conf" onchange="applyFilters()"><option value="">All</option>%s'
            "</select></label>" % "".join("<option>%s</option>" % esc(c) for c in CONFIDENCE_LEVELS),
            '<label>Category <select id="f-cat" onchange="applyFilters()"><option value="">All</option>%s'
            "</select></label>" % "".join("<option>%s</option>" % esc(c) for c in categories),
            '<label>Status <select id="f-status" onchange="applyFilters()"><option value="">All</option>'
            "<option>Active</option><option>Retired</option><option>Fixed</option></select></label>",
            '<label>Search <input id="f-text" type="search" oninput="applyFilters()"></label>',
            '<button type="button" onclick="expandAll(true)">Expand all</button> '
            '<button type="button" onclick="expandAll(false)">Collapse all</button> '
            '<span id="f-count" role="status"></span></div>']
    ordered = data.ranked + [f for f in data.findings if f.get("status", "Active") != "Active"]
    for finding in ordered:
        body.append(render_card(finding, data))
    if not ordered:
        body.append("<p>No findings recorded.</p>")
    return page("Performance findings: %s" % data.project.name, "".join(body), data, "findings.html")


def build_html(project, out_dir):
    data = ReportData(project)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(render_index(data), encoding="utf-8")
    (out_dir / "findings.html").write_text(render_findings(data), encoding="utf-8")
    return [out_dir / "index.html", out_dir / "findings.html"]


# ---------------------------------------------------------------- Markdown

def md(text):
    return str(text if text is not None else "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def fence(text):
    text = str(text or "")
    ticks = "````" if "```" in text else "```"
    return "%s\n%s\n%s" % (ticks, text.rstrip(), ticks)


def build_markdown(project, out_path):
    data = ReportData(project)
    counts = data.counts
    lines = ["# Performance analysis: %s" % data.project.name, "",
             "- Scope: %s" % data.scope_text(), "- Stack: %s" % data.stack_text(),
             "- Generated: %s by %s" % (data.generated, data.context.get("operator")), "",
             "> **Honest limits.** " + " ".join(HONEST_LIMITS[:3]), "", "## Summary", "",
             "| Measure | Count |", "|---|---|", "| Active findings | %d |" % counts["total"]]
    for level in IMPACT_LEVELS:
        lines.append("| %s impact (estimated) | %d |" % (level, counts["byImpact"][level]))
    for conf in CONFIDENCE_LEVELS:
        lines.append("| %s | %d |" % (CONF_SHORT[conf], counts["byConfidence"][conf]))
    lines += ["| Quick wins | %d |" % counts["quickWins"], "| Independently reviewed | %s%% |" % counts["reviewedPct"],
              "| Measurements recorded | %d |" % len(data.measurements), "", "## Top findings by priority", ""]
    if data.ranked:
        lines += ["| # | ID | Title | Journey | Impact (est.) | Confidence | Effort | Score |",
                  "|---|---|---|---|---|---|---|---|"]
        for rank, f in enumerate(data.ranked[:10], 1):
            lines.append("| %d | %s | %s | %s | %s | %s | %s | %.3f |" % (
                rank, f["id"], md(f["title"]), md(f["journey"]), impact_level(f), f["confidence"], f["effort"],
                priority_score(f)))
    else:
        lines.append("No active findings.")
    lines += ["", "## Call paths", ""]
    if not data.callpaths:
        lines.append("No call path saved.")
    for callpath in data.callpaths:
        lines += ["### %s" % callpath["journey"], "", "| Hop | Layer | Name | Source | Evidence | Findings |",
                  "|---|---|---|---|---|---|"]
        for hop in callpath["hops"]:
            linked = ", ".join(f["id"] for f in data.hop_findings.get(hop["id"], [])) or "-"
            lines.append("| %s | %s | %s | %s | %s | %s |" % (hop["id"], hop["layer"], md(hop["name"]),
                                                              md(ref_text(hop.get("sourceRef"))),
                                                              md(hop.get("evidence")), linked))
        lines.append("")
    lines += ["## By category", ""]
    for category, number in counts["byCategory"].items():
        lines.append("- %s: %d" % (category, number))
    lines += ["", "## What to measure first", ""]
    for index, item in enumerate(data.measure_first, 1):
        lines.append("%d. %s (confirms %s)" % (index, item["howToConfirm"], ", ".join(item["findingIds"])))
    if not data.measure_first:
        lines.append("Nothing outstanding.")
    lines += ["", "## Assumptions and missing inputs", ""]
    ctx = data.context
    lines += ["- Environment: %s" % (ctx.get("environment") or "not provided"),
              "- Symptoms: %s" % ("; ".join(ctx.get("symptoms", [])) or "none provided"),
              "- Data volumes: %s" % ("; ".join("%s = %s" % (v.get("name"), v.get("value"))
                                               for v in ctx.get("dataVolumes", [])) or "none provided")]
    if data.stack == "Unknown":
        lines.append("- **Stack unknown:** generic patterns only; findings carry lower confidence.")
    for m in data.missing:
        lines.append("- Missing: **%s** - %s" % (m["item"], m["why"]))
    lines += ["", "## Findings", ""]
    for f in data.ranked + [x for x in data.findings if x.get("status", "Active") != "Active"]:
        rec = f["recommendation"]
        imp = f["estimatedImpact"]
        review = (f.get("review") or {}).get("status") or "Not reviewed"
        lines += ["### %s - %s" % (f["id"], f["title"]), "",
                  "- Status: %s | Journey: %s | Category: %s | Anti-pattern: %s" % (
                      f.get("status", "Active"), f["journey"], f["category"], f["antiPattern"]),
                  "- Estimated impact: **%s** (estimate, not a measurement) | Confidence: **%s** | Effort: **%s** | "
                  "Score: %.3f | Review: %s" % (imp["level"], CONF_SHORT[f["confidence"]], f["effort"],
                                                 priority_score(f), review),
                  "- Source: `%s`" % ref_text(f["sourceRef"]), "- Call-path hops: %s" % (
                      ", ".join(f.get("callPathHopIds", [])) or "-"), "",
                  "**Code as found**", "", fence(f["excerpt"]), "", "**Mechanism.** %s" % f["mechanism"], "",
                  "**Trigger.** %s" % f["trigger"], "",
                  "**Estimated impact basis.** %s %s" % (imp["basis"], imp["magnitudeNote"]), ""]
        for m in measurements_for(data.measurements, f["id"]):
            lines.append("**Measured:** %s before %s %s%s (source: %s, %s)" % (
                m["metric"], m["before"], m["unit"], (", after %s" % m["after"]) if m.get("after") is not None
                else "", m["source"], m["measuredOn"]))
            lines.append("")
        lines += ["**How to confirm.** %s" % f["howToConfirm"], "", "**Recommendation.** %s" % rec["summary"], ""]
        lines += ["%d. %s" % (i, s) for i, s in enumerate(rec["steps"], 1)]
        lines.append("")
        if str(rec.get("before", "")).strip():
            lines += ["**Before**", "", fence(rec["before"]), ""]
        if str(rec.get("after", "")).strip():
            lines += ["**After**", "", fence(rec["after"]), ""]
        lines += ["**Guidance.** %s" % rec.get("docsRef"), "", "**Trade-offs.** %s" % f["tradeoffs"], "",
                  "**Risk and retest.** %s" % f["risk"], ""]
    lines += ["## Honest limits", ""] + ["- %s" % t for t in HONEST_LIMITS] + [""]
    escaped, marker = [], None
    for line in "\n".join(lines).split("\n"):
        if marker is None and line.startswith("```"):
            marker = line.strip()
            escaped.append(line)
        elif marker is not None and line.strip() == marker:
            marker = None
            escaped.append(line)
        else:
            esc_line = lambda s: s.replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
            if marker:
                escaped.append(line)
            elif line.startswith("> "):
                escaped.append("> " + esc_line(line[2:]))
            else:
                escaped.append(esc_line(line))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(escaped), encoding="utf-8")
    return out_path
