"""Self-contained HTML report (inline CSS/JS/SVG, no external resources, works offline) and Markdown copy.

All text that comes from the analysed application or from agents is treated as untrusted and HTML-escaped.
"""
import html
import math
import re

from br_core import (CATEGORY_CODE, CATEGORY_IDS, CATEGORY_NAME, CATEGORY_NO, CATEGORY_SHORT, HONEST_LIMITS, LAYERS,
                     active_journeys, active_rules, compute_stats, confirmation_status, journey_slugs, now_iso, ref_text,
                     review_status, rule_layers, rule_strength, step_gaps)

CAT_COLOURS = ["#1d70b8", "#00703c", "#6f72af", "#d4351c", "#a14a00", "#0b6e75", "#a8266b", "#6b5200", "#4c2c92", "#3d3d3d"]
STRENGTH_LABEL = {"Authoritative": "Authoritative", "UiOnly": "UI only", "DbOnly": "DB only (hidden)", "Partial": "Partial"}
STRENGTH_CLASS = {"Authoritative": "ok", "UiOnly": "bad", "DbOnly": "warn", "Partial": "warn"}

CSS = """
:root{--ok:#00703c;--bad:#d4351c;--warn:#a14a00;--none:#505a5f;--ink:#0b0c0c;--bg:#f3f2f1;--card:#fff;--line:#b1b4b6;--blue:#1d70b8;--dark:#0b0c0c}
*{box-sizing:border-box}body{font-family:Segoe UI,Arial,sans-serif;margin:0;background:var(--bg);color:var(--ink);line-height:1.45}
header{background:var(--dark);color:#fff;padding:16px 28px;display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px;align-items:flex-start}
header h1{margin:0;font-size:22px}header .meta{font-size:13px;color:#dcdcdc;margin-top:6px}
.viewtoggle{display:flex;gap:0;align-items:center}.viewtoggle span{font-size:12px;margin-right:8px;color:#dcdcdc}
.viewtoggle button{background:#fff;color:#0b0c0c;border:2px solid #fff;padding:6px 12px;font-size:13px;cursor:pointer;font-weight:600}
.viewtoggle button[aria-pressed=true]{background:var(--blue);color:#fff}.viewtoggle button:first-of-type{border-radius:4px 0 0 4px}.viewtoggle button:last-of-type{border-radius:0 4px 4px 0}
nav{background:var(--blue);padding:8px 28px;overflow-x:auto;white-space:nowrap}nav a{color:#fff;margin-right:18px;font-size:14px}
a{color:#003078}nav a:focus,a:focus,button:focus,summary:focus,input:focus,select:focus{outline:3px solid #fd0;outline-offset:1px}
main{padding:20px 28px;max-width:1500px;margin:auto}h2{margin:28px 0 10px;font-size:18px;border-bottom:3px solid var(--blue);padding-bottom:4px}
h3{font-size:15px;margin:14px 0 6px}h4{font-size:13px;margin:10px 0 4px;color:#333;text-transform:uppercase;letter-spacing:.03em}
.cards{display:flex;flex-wrap:wrap;gap:12px}.card{background:var(--card);border:1px solid var(--line);border-top:5px solid var(--none);border-radius:4px;padding:12px 16px;min-width:140px;flex:1}
.card .n{font-size:30px;font-weight:700}.card .l{font-size:13px;color:#333}.card .d{font-size:12px;color:#444;margin-top:2px}
.card.ok{border-top-color:var(--ok)}.card.bad{border-top-color:var(--bad)}.card.warn{border-top-color:var(--warn)}.card.blue{border-top-color:var(--blue)}
.minicards{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:8px;margin-top:10px}.mini{background:#fff;border:1px solid var(--line);border-left:6px solid #888;padding:6px 10px;font-size:13px}.mini b{font-size:20px;margin-right:6px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:14px;margin-bottom:12px}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:14px}
table{border-collapse:collapse;width:100%;background:var(--card);font-size:13px}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:#1f3864;color:#fff}tr:nth-child(even) td{background:#fafafa}td.none{background:#fff4e5!important;color:#6b3a00;font-style:italic}td.num{text-align:center}
.badge{display:inline-block;padding:2px 8px;border-radius:10px;color:#fff;font-size:12px;font-weight:600;white-space:nowrap;margin:1px 2px 1px 0}
.badge.ok{background:var(--ok)}.badge.bad{background:var(--bad)}.badge.warn{background:var(--warn)}.badge.none{background:var(--none)}.badge.blue{background:var(--blue)}
.badge.outline{background:#fff;color:#333;border:1px solid #666}
.bar{display:flex;height:14px;border-radius:3px;overflow:hidden;background:#e0e0e0;min-width:120px}.bar span{display:block;height:100%}
.row{display:flex;align-items:center;gap:8px;margin:4px 0;font-size:13px}.row .lab{min-width:150px}.row .bar{flex:1}.row .val{min-width:36px;text-align:right}
.banner{border-left:6px solid var(--warn);background:#fff4e5;padding:10px 14px;margin:12px 0;font-size:14px}.banner.info{border-color:var(--blue);background:#e8f1f8}
.att{border-left:5px solid var(--warn);background:#fff8e1;padding:8px 12px;margin:6px 0}.att.red{border-color:var(--bad);background:#fdecea}
details.rule{background:#fff;border:1px solid var(--line);border-left:6px solid #888;border-radius:4px;margin:8px 0}
details.rule>summary{cursor:pointer;padding:8px 12px;list-style:none}details.rule>summary::-webkit-details-marker{display:none}
details.rule>summary::before{content:"\\25B6";display:inline-block;margin-right:8px;font-size:11px;transition:transform .1s}details.rule[open]>summary::before{transform:rotate(90deg)}
.rid{font-family:Consolas,monospace;font-size:12px;background:#eee;padding:1px 5px;border-radius:3px;margin-right:4px}
.plain{display:block;margin:3px 0 0 20px;color:#333;font-size:13px}.rbody{padding:4px 16px 12px 16px;border-top:1px solid #e5e5e5}
.sec{background:#f6f6f6;border:1px solid var(--line);border-radius:3px;padding:6px 10px;margin:6px 0}
pre{white-space:pre-wrap;background:#f6f6f6;border:1px solid var(--line);padding:8px;margin:4px 0;font-family:Consolas,monospace;font-size:12px;overflow-x:auto}
code{font-family:Consolas,monospace;font-size:12px}.sub{font-size:12px;color:#444}.kv b{display:inline-block;min-width:130px}
.svgwrap{overflow-x:auto;background:#fff;border:1px solid var(--line);padding:8px;margin:8px 0}
.filters{display:flex;flex-wrap:wrap;gap:10px;margin:10px 0}.filters select,.filters input{padding:6px;border:1px solid #666;border-radius:3px;font-size:13px}
.stephead{margin-top:22px;border-bottom:2px solid var(--line)}.btn{background:#fff;border:1px solid #666;border-radius:3px;padding:4px 10px;cursor:pointer;font-size:13px}
body[data-view=business] .tech{display:none!important}body[data-view=technical] .biz{display:none!important}
.legend span{display:inline-block;margin-right:14px;font-size:13px}.legend i{display:inline-block;width:12px;height:12px;margin-right:4px;vertical-align:middle}
@media print{nav,.filters,.viewtoggle,.btn{display:none!important}body{background:#fff}header{background:#fff;color:#000}header .meta{color:#000}
body[data-view] .tech,body[data-view] .biz{display:block!important}details.rule .rbody{display:block}.card,.panel,details.rule{break-inside:avoid}}
"""

JS = """
function setView(v){document.body.setAttribute('data-view',v);
 document.querySelectorAll('.viewtoggle button').forEach(function(b){b.setAttribute('aria-pressed',b.dataset.v===v?'true':'false');});
 try{localStorage.setItem('br-view',v);}catch(e){}}
(function(){var v='technical';try{v=localStorage.getItem('br-view')||'technical';}catch(e){}setView(v);})();
function expandAll(open){document.querySelectorAll('details.rule').forEach(function(d){d.open=open;});}
window.addEventListener('beforeprint',function(){document.querySelectorAll('details').forEach(function(d){d.open=true;});});
function applyFilters(){
 var g=function(id){var e=document.getElementById(id);return e?e.value:'';};
 var q=g('f-q').toLowerCase(),c=g('f-cat'),m=g('f-mod'),l=g('f-layer'),cf=g('f-conf'),r=g('f-rev'),s=g('f-str'),n=0;
 document.querySelectorAll('tr.rrow').forEach(function(tr){var d=tr.dataset;
  var ok=(!c||d.cat===c)&&(!m||d.mod===m)&&(!l||(d.layer||'').split('|').indexOf(l)>=0)&&(!cf||d.conf===cf)&&(!r||d.rev===r)&&(!s||d.str===s)&&(!q||tr.textContent.toLowerCase().indexOf(q)>=0);
  tr.style.display=ok?'':'none';if(ok)n++;});
 var cnt=document.getElementById('f-count');if(cnt)cnt.textContent=n+' rule(s) shown';}
"""


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def cat_badge(category):
    index = CATEGORY_NO.get(category, 0)
    colour = CAT_COLOURS[index - 1] if index else "#444"
    return '<span class="badge" style="background:%s" title="%s">%d %s</span>' % (
        colour, esc(CATEGORY_NAME.get(category, category)), index, esc(category))


def badge(text, css="none", title=""):
    return '<span class="badge %s"%s>%s</span>' % (css, (' title="%s"' % esc(title)) if title else "", esc(text))


def review_badge(rule):
    status = review_status(rule)
    if status == "Approved":
        return badge("Reviewer approved", "ok", "Independently reviewed against the cited source")
    if status == "ChangesRequested":
        return badge("Changes requested", "bad", (rule.get("review") or {}).get("notes") or "")
    return badge("Unreviewed", "none", "Not yet independently reviewed")


def confirm_badge(rule):
    status = confirmation_status(rule)
    if status == "Confirmed":
        return badge("SME confirmed", "ok", "Confirmed by %s" % (rule.get("humanConfirmation") or {}).get("by", ""))
    if status == "Disputed":
        return badge("SME disputed", "bad", (rule.get("humanConfirmation") or {}).get("note", ""))
    return badge("Not SME-confirmed", "outline")


def strength_badge(rule):
    strength = rule_strength(rule)
    return badge(STRENGTH_LABEL[strength], STRENGTH_CLASS[strength])


def page(title, subtitle, nav, body, active_view=True):
    toggle = ('<div class="viewtoggle" role="group" aria-label="Choose view"><span>View:</span>'
              '<button type="button" data-v="business" aria-pressed="false" onclick="setView(\'business\')">Business view</button>'
              '<button type="button" data-v="technical" aria-pressed="true" onclick="setView(\'technical\')">Technical view</button></div>'
              if active_view else "")
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s</title><style>%s</style></head><body data-view="technical"><header><div><h1>%s</h1><div class="meta">%s</div></div>%s</header>'
            '<nav aria-label="Report pages">%s</nav><main>%s</main><script>%s</script></body></html>'
            % (esc(title), CSS, esc(title), subtitle, toggle, nav, body, JS))


def _nav(journeys, slugs, has_unassigned):
    items = ['<a href="index.html">Overview</a>', '<a href="rules.html">All rules</a>']
    for journey in journeys:
        items.append('<a href="journey-%s.html">%s</a>' % (esc(slugs[journey["id"]]), esc(journey["name"])))
    if has_unassigned:
        items.append('<a href="journey-unassigned.html">Not linked to a journey</a>')
    return "".join(items)


def _meta(context, version, generated, built_by):
    return ("Project <b>%s</b> &middot; report v%s &middot; generated %s &middot; by %s &middot; operator %s"
            % (esc(context.get("project")), esc(version), esc(generated), esc(built_by), esc(context.get("operator"))))


def card(label, number, css="", detail=""):
    return ('<div class="card %s"><div class="n">%s</div><div class="l">%s</div><div class="d">%s</div></div>'
            % (css, esc(number), esc(label), esc(detail)))


def bar_row(label, value, total, colour="#1d70b8"):
    width = 100.0 * value / total if total else 0
    return ('<div class="row"><span class="lab">%s</span><div class="bar" role="img" aria-label="%s: %d of %d"><span style="width:%.1f%%;background:%s"></span></div>'
            '<span class="val">%d</span></div>' % (esc(label), esc(label), value, total, width, colour, value))


def source_cell(rule):
    parts = []
    for entry in rule.get("enforcement", []) or []:
        parts.append("<code>%s</code>" % esc(ref_text(entry.get("sourceRef"))))
    return "<br>".join(parts)


def rule_link(rule_id, rules_by_id, journey_pages):
    rule = rules_by_id.get(rule_id)
    target = journey_pages.get(rule_id, "rules.html")
    return '<a href="%s#%s">%s</a>' % (esc(target), esc(rule_id), esc(rule_id)) if rule else esc(rule_id)


# ------------------------------------------------------------------ SVG

def _wrap(text, width, max_lines):
    words, lines, current = str(text).split(), [], ""
    for word in words:
        if len(current) + len(word) + (1 if current else 0) <= width:
            current = (current + " " + word).strip()
        else:
            if current:
                lines.append(current)
            current = word[:width]
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:max(1, width - 1)] + "\u2026"
    return lines or [""]


def journey_svg(journey, rules_by_id):
    steps = journey.get("steps", [])
    lanes = []
    for step in steps:
        actor = step.get("actor") or "Unspecified"
        if actor not in lanes:
            lanes.append(actor)
    col_w, box_w, box_h, left, top = 176, 148, 62, 150, 16
    badge_w, badge_h = 34, 18
    max_cats = 1
    step_cats = []
    for step in steps:
        counts = {}
        for rid in step.get("ruleIds", []):
            rule = rules_by_id.get(rid)
            if rule and rule.get("status", "Active") != "Retired":
                counts[rule["category"]] = counts.get(rule["category"], 0) + 1
        ordered = [(c, counts[c]) for c in CATEGORY_IDS if c in counts]
        step_cats.append(ordered)
        max_cats = max(max_cats, len(ordered))
    badge_rows = max(1, int(math.ceil(max_cats / 4.0)))
    lane_h = 14 + box_h + 8 + badge_rows * (badge_h + 2) + 12
    width = left + len(steps) * col_w + 20
    height = top + len(lanes) * lane_h + 10
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-labelledby="jt-%s">'
           % (width, height, width, height, esc(journey["id"])),
           '<title id="jt-%s">Journey %s: %d steps across %d actors. Rule badges show category and count per step.</title>'
           % (esc(journey["id"]), esc(journey["name"]), len(steps), len(lanes)),
           '<defs><marker id="arr-%s" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#333"/></marker></defs>'
           % esc(journey["id"])]
    for index, lane in enumerate(lanes):
        y = top + index * lane_h
        out.append('<rect x="0" y="%d" width="%d" height="%d" fill="%s" stroke="#b1b4b6"/>' % (y, width, lane_h, "#f8f8f8" if index % 2 == 0 else "#eef3f8"))
        lines = _wrap(lane, 16, 3)
        for li, line in enumerate(lines):
            out.append('<text x="8" y="%d" font-size="12" font-weight="700" fill="#0b0c0c">%s</text>' % (y + 22 + li * 14, esc(line)))
    positions = {}
    for index, step in enumerate(steps):
        lane = lanes.index(step.get("actor") or "Unspecified")
        x = left + index * col_w + (col_w - box_w) // 2
        y = top + lane * lane_h + 14
        positions[step["id"]] = (x, y, index)
    drawn = set()
    explicit = any(step.get("next") for step in steps)
    for index, step in enumerate(steps):
        targets = step.get("next") if explicit else ([steps[index + 1]["id"]] if index + 1 < len(steps) else [])
        for target in targets or []:
            if target not in positions or (step["id"], target) in drawn:
                continue
            drawn.add((step["id"], target))
            sx, sy, si = positions[step["id"]]
            tx, ty, ti = positions[target]
            if ti > si:
                x1, y1, x2, y2 = sx + box_w, sy + box_h // 2, tx, ty + box_h // 2
                out.append('<path d="M%d,%d C%d,%d %d,%d %d,%d" fill="none" stroke="#333" stroke-width="1.6" marker-end="url(#arr-%s)"/>'
                           % (x1, y1, x1 + 24, y1, x2 - 24, y2, x2, y2, esc(journey["id"])))
            else:
                x1, y1, x2, y2 = sx + box_w // 2, sy + box_h, tx + box_w // 2, ty + box_h
                out.append('<path d="M%d,%d C%d,%d %d,%d %d,%d" fill="none" stroke="#a14a00" stroke-width="1.6" stroke-dasharray="5,3" marker-end="url(#arr-%s)"/>'
                           % (x1, y1, x1, y1 + 24, x2, y2 + 24, x2, y2, esc(journey["id"])))
    for index, step in enumerate(steps):
        x, y, _ = positions[step["id"]]
        label_lines = _wrap("%d. %s" % (index + 1, step.get("name", "")), 22, 2)
        out.append('<a href="#step-%s-%s" aria-label="Step %d: %s"><g>' % (esc(journey["id"]), esc(step["id"]), index + 1, esc(step.get("name", ""))))
        out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="8" fill="#fff" stroke="#1d70b8" stroke-width="2"/>' % (x, y, box_w, box_h))
        for li, line in enumerate(label_lines):
            out.append('<text x="%d" y="%d" font-size="12" font-weight="700" fill="#0b0c0c">%s</text>' % (x + 8, y + 18 + li * 14, esc(line)))
        sub = _wrap(step.get("module") or "", 24, 1)[0]
        out.append('<text x="%d" y="%d" font-size="10" fill="#505a5f">%s</text>' % (x + 8, y + box_h - 8, esc(sub)))
        out.append('</g></a>')
        for bi, (category, count) in enumerate(step_cats[index]):
            bx = x + (bi % 4) * (badge_w + 2)
            by = y + box_h + 6 + (bi // 4) * (badge_h + 2)
            out.append('<g><title>%s: %d rule(s)</title><rect x="%d" y="%d" width="%d" height="%d" rx="3" fill="%s"/>'
                       '<text x="%d" y="%d" font-size="10" font-weight="700" fill="#fff" text-anchor="middle">%s %d</text></g>'
                       % (esc(CATEGORY_NAME[category]), count, bx, by, badge_w, badge_h, CAT_COLOURS[CATEGORY_NO[category] - 1],
                          bx + badge_w // 2, by + 13, CATEGORY_CODE[category], count))
        if not step_cats[index]:
            note = "no rules found" if step.get("noRulesNote") else "no rules recorded"
            out.append('<text x="%d" y="%d" font-size="10" fill="#a14a00" font-style="italic">%s</text>' % (x, y + box_h + 18, note))
    out.append("</svg>")
    return "".join(out)


def workflow_transitions(rules):
    transitions = []
    for rule in rules:
        transition = rule.get("statusTransition")
        if rule.get("category") == "WORKFLOW" and isinstance(transition, dict) and transition.get("from") and transition.get("to"):
            transitions.append({"from": str(transition["from"]), "to": str(transition["to"]), "by": str(transition.get("by", "")),
                                "ruleId": rule["id"]})
    return transitions


def workflow_svg(transitions, key):
    states = []
    for t in transitions:
        for s in (t["from"], t["to"]):
            if s not in states:
                states.append(s)
    incoming = {s: 0 for s in states}
    for t in transitions:
        if t["from"] != t["to"]:
            incoming[t["to"]] += 1
    level = {}
    roots = [s for s in states if incoming[s] == 0] or states[:1]
    queue = []
    for root in roots + [s for s in states if s not in roots]:
        if root in level:
            continue
        level[root] = 0 if root in roots else max(level.values() or [0]) + 1
        queue = [root]
        while queue:
            current = queue.pop(0)
            for t in transitions:
                if t["from"] == current and t["to"] not in level:
                    level[t["to"]] = level[current] + 1
                    queue.append(t["to"])
    columns = {}
    for s in states:
        columns.setdefault(level[s], []).append(s)
    col_w, row_h, box_w, box_h, pad = 190, 70, 130, 38, 20
    pos = {}
    for lv, members in columns.items():
        for i, s in enumerate(members):
            pos[s] = (pad + lv * col_w, pad + i * row_h)
    width = pad * 2 + (max(columns) + 1) * col_w
    height = pad * 2 + max(len(m) for m in columns.values()) * row_h + 40
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-labelledby="wt-%s">'
           '<title id="wt-%s">Workflow state diagram with %d states and %d transitions. A table below gives the same information.</title>'
           '<defs><marker id="wa-%s" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#333"/></marker></defs>'
           % (width, height, width, height, esc(key), esc(key), len(states), len(transitions), esc(key))]
    for t in transitions:
        sx, sy = pos[t["from"]]
        tx, ty = pos[t["to"]]
        title = "<title>%s: %s to %s by %s</title>" % (esc(t["ruleId"]), esc(t["from"]), esc(t["to"]), esc(t["by"]))
        label = esc((t["by"] or "")[:26])
        if t["from"] == t["to"]:
            x = sx + box_w // 2
            out.append('<path d="M%d,%d C%d,%d %d,%d %d,%d" fill="none" stroke="#333" stroke-width="1.5" marker-end="url(#wa-%s)">%s</path>'
                       % (x - 14, sy, x - 30, sy - 30, x + 30, sy - 30, x + 14, sy, esc(key), title))
            out.append('<text x="%d" y="%d" font-size="10" text-anchor="middle" fill="#0b0c0c">%s</text>' % (x, sy - 24, label))
        elif level[t["to"]] > level[t["from"]]:
            x1, y1, x2, y2 = sx + box_w, sy + box_h // 2, tx, ty + box_h // 2
            out.append('<path d="M%d,%d C%d,%d %d,%d %d,%d" fill="none" stroke="#333" stroke-width="1.5" marker-end="url(#wa-%s)">%s</path>'
                       % (x1, y1, x1 + 30, y1, x2 - 30, y2, x2, y2, esc(key), title))
            out.append('<text x="%d" y="%d" font-size="10" text-anchor="middle" fill="#0b0c0c" stroke="#fff" stroke-width="3" paint-order="stroke">%s</text>'
                       % ((x1 + x2) // 2, (y1 + y2) // 2 - 4, label))
        else:
            x1, y1, x2, y2 = sx + box_w // 2, sy + box_h, tx + box_w // 2, ty + box_h
            out.append('<path d="M%d,%d C%d,%d %d,%d %d,%d" fill="none" stroke="#a14a00" stroke-dasharray="5,3" stroke-width="1.5" marker-end="url(#wa-%s)">%s</path>'
                       % (x1, y1, x1, y1 + 34, x2, y2 + 34, x2, y2, esc(key), title))
            out.append('<text x="%d" y="%d" font-size="10" text-anchor="middle" fill="#6b3a00">%s</text>' % ((x1 + x2) // 2, max(y1, y2) + 30, label))
    for s in states:
        x, y = pos[s]
        out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="18" fill="#e8f1f8" stroke="#1d70b8" stroke-width="2"/>' % (x, y, box_w, box_h))
        out.append('<text x="%d" y="%d" font-size="12" font-weight="700" text-anchor="middle" fill="#0b0c0c">%s</text>' % (x + box_w // 2, y + 24, esc(s[:20])))
    out.append("</svg>")
    return "".join(out)


def _mm_label(text):
    return re.sub(r"[\"\[\]{}()<>|#;`]", "'", str(text)).strip() or "-"


def mermaid_journey(journey):
    lines = ["flowchart LR"]
    steps = journey.get("steps", [])
    for step in steps:
        lines.append('  %s["%s<br/>%s"]' % ("S_" + re.sub(r"\W", "_", step["id"]), _mm_label(step.get("name")), _mm_label(step.get("actor"))))
    explicit = any(step.get("next") for step in steps)
    for index, step in enumerate(steps):
        targets = step.get("next") if explicit else ([steps[index + 1]["id"]] if index + 1 < len(steps) else [])
        for target in targets or []:
            lines.append("  S_%s --> S_%s" % (re.sub(r"\W", "_", step["id"]), re.sub(r"\W", "_", target)))
    return "\n".join(lines)


def mermaid_workflow(transitions):
    lines = ["stateDiagram-v2"]
    def node(name):
        return re.sub(r"\W", "_", name) or "state"
    for s in sorted({x for t in transitions for x in (t["from"], t["to"])}):
        lines.append('  state "%s" as %s' % (_mm_label(s), node(s)))
    for t in transitions:
        lines.append("  %s --> %s: %s" % (node(t["from"]), node(t["to"]), _mm_label(t["by"])))
    return "\n".join(lines)


# ------------------------------------------------------------------ rule cards

def _kv(label, value):
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value)
    return '<div class="kv"><b>%s</b>%s</div>' % (esc(label), esc(value))


def rule_card(rule, rules_by_id, rule_pages, journeys_by_id, slugs):
    index = CATEGORY_NO.get(rule["category"], 1)
    layers = "".join(badge(layer, "outline") for layer in rule_layers(rule))
    attrs = ('id="%s" data-cat="%s"' % (esc(rule["id"]), esc(rule["category"])))
    head = ('<summary>%s %s <b>%s</b> %s %s %s %s%s<span class="plain">%s</span></summary>'
            % ('<span class="rid">%s</span>' % esc(rule["id"]), cat_badge(rule["category"]), esc(rule["title"]), layers,
               strength_badge(rule), review_badge(rule), confirm_badge(rule),
               badge("Impact " + rule.get("impact", "?"), "outline") if rule.get("impact") == "High" else "",
               esc(rule["plainSummary"])))
    body = ['<div class="rbody">']
    body.append('<div class="sec biz"><b>In plain language:</b> %s</div>' % esc(rule["plainSummary"]))
    body.append('<div class="tech"><h4>Statement</h4><p>%s</p>' % esc(rule["statement"]))
    if rule.get("formula"):
        body.append("<h4>Formula</h4><pre>%s</pre>" % esc(rule["formula"]))
    body.append("</div>")
    meta = [_kv("Module", rule.get("module")), _kv("Roles affected", rule.get("rolesAffected")),
            _kv("Impact", rule.get("impact")), _kv("Confidence", rule.get("confidence"))]
    if rule.get("statusTransition"):
        t = rule["statusTransition"]
        meta.append(_kv("Transition", "%s \u2192 %s (by %s)" % (t.get("from"), t.get("to"), t.get("by"))))
    for label, key in (("Triggers", "triggers"), ("Recipients", "recipients"), ("Schedule", "schedule"), ("Period", "period"),
                       ("Audit fields", "auditFields")):
        meta.append(_kv(label, rule.get(key)))
    body.append('<div class="biz-meta">%s</div>' % "".join(meta))
    tech = ['<div class="tech">']
    tech.append(_kv("Inputs", rule.get("inputs")) + _kv("Outputs", rule.get("outputs")))
    for key, label in (("thresholds", "Thresholds"), ("constants", "Constants")):
        values = rule.get(key)
        if values:
            tech.append("<h4>%s</h4><table><tr><th>Name</th><th>Value</th></tr>%s</table>" % (
                label, "".join("<tr><td>%s</td><td><code>%s</code></td></tr>" % (esc(k), esc(v)) for k, v in values.items())))
    if rule.get("messages"):
        tech.append("<h4>User-facing messages (exact)</h4><ul>%s</ul>" % "".join("<li><code>%s</code></li>" % esc(m) for m in rule["messages"]))
    tech.append("<h4>Enforcement and source</h4>")
    for entry in rule.get("enforcement", []) or []:
        tech.append('<div class="sec">%s %s <code>%s</code>%s<pre>%s</pre></div>' % (
            badge(entry.get("layer", "?"), "outline"), badge(entry.get("strength", "?"), STRENGTH_CLASS.get(entry.get("strength"), "none")),
            esc(ref_text(entry.get("sourceRef"))), (" <span class=\"sub\">(%s codebase)</span>" % esc(entry["codebase"])) if entry.get("codebase") else "",
            esc(entry.get("excerpt"))))
    tech.append("</div>")
    body.extend(tech)
    if rule.get("conflicts"):
        body.append('<div class="att red"><b>Conflicting enforcement</b><ul>%s</ul></div>' % "".join(
            "<li>%s%s</li>" % (esc(c.get("description")), (" <span class=\"sub\">(%s)</span>" % esc(c.get("detail"))) if c.get("detail") else "")
            for c in rule["conflicts"]))
    legacy = rule.get("legacy") or {}
    if legacy.get("status") and legacy["status"] != "NotApplicable":
        body.append('<div class="sec"><b>Legacy parity:</b> %s%s%s</div>' % (
            badge(legacy["status"], "ok" if legacy["status"] == "Same" else "warn"),
            (" <code class=\"tech\">%s</code>" % esc(ref_text(legacy.get("sourceRef")))) if legacy.get("sourceRef") else "",
            (" &mdash; %s" % esc(legacy["note"])) if legacy.get("note") else ""))
    if rule.get("relatedRuleIds"):
        body.append("<div class=\"kv\"><b>Related rules</b>%s</div>" % ", ".join(rule_link(r, rules_by_id, rule_pages) for r in rule["relatedRuleIds"]))
    if rule.get("openQuestions"):
        body.append('<div class="att"><b>Open questions</b><ul>%s</ul></div>' % "".join("<li>%s</li>" % esc(q) for q in rule["openQuestions"]))
    review = rule.get("review") or {}
    confirmation = rule.get("humanConfirmation") or {}
    status_lines = ["Review: %s%s" % (review_status(rule), (" by %s on %s" % (review.get("by"), review.get("at"))) if review.get("by") else ""),
                    "SME confirmation: %s%s" % (confirmation_status(rule).replace("None", "not yet confirmed"),
                                                (" by %s on %s" % (confirmation.get("by"), confirmation.get("at"))) if confirmation else ""),
                    "Revision %s" % rule.get("revision", 1)]
    body.append('<div class="sub">%s</div>' % " &middot; ".join(esc(s) for s in status_lines))
    if review.get("notes"):
        body.append('<div class="sub">Reviewer notes: %s</div>' % esc(review["notes"]))
    if confirmation.get("note"):
        body.append('<div class="sub">SME note: %s</div>' % esc(confirmation["note"]))
    body.append("</div>")
    return '<details class="rule" %s style="border-left-color:%s">%s%s</details>' % (attrs, CAT_COLOURS[index - 1], head, "".join(body))


# ------------------------------------------------------------------ pages

def build_all(project, data, built_by):
    context = data["context"]
    context["reportVersion"] = int(context.get("reportVersion", 0)) + 1
    version = context["reportVersion"]
    generated = now_iso()
    journeys = active_journeys(data["journeys"])
    rules = active_rules(data["rules"])
    rules_by_id = {r["id"]: r for r in data["rules"]}
    slugs = journey_slugs(journeys)
    journeys_by_id = {j["id"]: j for j in journeys}
    stats = compute_stats(data)
    unassigned = [r for r in rules if not [j for j in (r.get("journeyIds") or []) if j in journeys_by_id]]
    nav = _nav(journeys, slugs, bool(unassigned))
    meta = _meta(context, version, generated, built_by)

    rule_pages = {}
    for journey in journeys:
        for rule in rules:
            if journey["id"] in (rule.get("journeyIds") or []) and rule["id"] not in rule_pages:
                rule_pages[rule["id"]] = "journey-%s.html" % slugs[journey["id"]]
    for rule in unassigned:
        rule_pages[rule["id"]] = "journey-unassigned.html"

    project.reports_dir.mkdir(parents=True, exist_ok=True)
    for old in list(project.reports_dir.glob("journey-*.html")) + [project.reports_dir / "index.html", project.reports_dir / "rules.html"]:
        if old.exists():
            old.unlink()

    pages = {"index.html": page("Business rules - %s" % context.get("project"), meta, nav,
                                _index_body(data, stats, journeys, slugs, rules_by_id, rule_pages, version, generated)),
             "rules.html": page("All business rules - %s" % context.get("project"), meta, nav,
                                _rules_body(rules, stats, rule_pages, slugs))}
    for journey in journeys:
        pages["journey-%s.html" % slugs[journey["id"]]] = page(
            "Journey: %s" % journey["name"], meta, nav, _journey_body(journey, rules, rules_by_id, rule_pages, journeys_by_id, slugs))
    if unassigned:
        body = ['<p><a href="index.html">&larr; Overview</a></p><h2>Rules not linked to a journey</h2>'
                '<div class="banner">These rules have no journey. Link them to a journey step or confirm they are cross-cutting.</div>']
        body.extend(rule_card(r, rules_by_id, rule_pages, journeys_by_id, slugs) for r in unassigned)
        pages["journey-unassigned.html"] = page("Rules not linked to a journey", meta, nav, "".join(body))
    for name, content in pages.items():
        (project.reports_dir / name).write_text(content, encoding="utf-8")
    markdown_path = project.reports_dir / ("business-rules-%s.md" % context.get("project"))
    markdown_path.write_text(build_markdown(data, stats, journeys, rules, rules_by_id, version, generated, built_by), encoding="utf-8")
    return sorted(pages) + [markdown_path.name], version


def _journey_body(journey, rules, rules_by_id, rule_pages, journeys_by_id, slugs):
    journey_rules = [r for r in rules if journey["id"] in (r.get("journeyIds") or [])]
    out = ['<p><a href="index.html">&larr; Overview</a></p>', "<h2>%s <span class=\"sub\">%s</span></h2>" % (esc(journey["name"]), esc(journey["id"]))]
    if journey.get("description"):
        out.append("<p>%s</p>" % esc(journey["description"]))
    actors = []
    for step in journey.get("steps", []):
        if step.get("actor") and step["actor"] not in actors:
            actors.append(step["actor"])
    out.append('<p class="sub">Actors: %s &middot; %d steps &middot; %d rules</p>' % (esc(", ".join(actors)), len(journey.get("steps", [])), len(journey_rules)))
    if journey.get("evidence"):
        out.append('<p class="sub">Journey derived from: %s</p>' % esc("; ".join(journey["evidence"])))
    out.append('<h3>Journey flow</h3><div class="legend">%s</div><div class="svgwrap">%s</div>' % (
        "".join('<span><i style="background:%s"></i>%s %s</span>' % (CAT_COLOURS[CATEGORY_NO[c] - 1], CATEGORY_CODE[c], esc(CATEGORY_SHORT[c])) for c in CATEGORY_IDS),
        journey_svg(journey, rules_by_id)))
    out.append('<p><button class="btn" type="button" onclick="expandAll(true)">Expand all rules</button> '
               '<button class="btn" type="button" onclick="expandAll(false)">Collapse all</button></p>')
    shown = set()
    for index, step in enumerate(journey.get("steps", []), start=1):
        out.append('<h3 class="stephead" id="step-%s-%s">Step %d: %s <span class="sub">(%s &middot; %s%s)</span></h3>' % (
            esc(journey["id"]), esc(step["id"]), index, esc(step.get("name")), esc(step.get("actor")), esc(step.get("module")),
            (" &middot; " + esc(step["page"])) if step.get("page") else ""))
        step_rules = [rules_by_id[rid] for rid in step.get("ruleIds", []) if rid in rules_by_id and rules_by_id[rid].get("status", "Active") != "Retired"]
        if not step_rules:
            out.append('<div class="att">%s</div>' % (("No rules found at this step: %s (confirm with an SME)." % esc(step["noRulesNote"]))
                                                      if step.get("noRulesNote") else "No rules recorded for this step yet."))
        for rule in step_rules:
            shown.add(rule["id"])
            out.append(rule_card(rule, rules_by_id, rule_pages, journeys_by_id, slugs))
    loose = [r for r in journey_rules if r["id"] not in shown]
    if loose:
        out.append('<h3 class="stephead">Rules in this journey not tied to a step</h3>')
        out.extend(rule_card(r, rules_by_id, rule_pages, journeys_by_id, slugs) for r in loose)
    transitions = workflow_transitions(journey_rules)
    if transitions:
        key = esc(journey["id"])
        out.append('<h2>Workflow state diagram</h2><div class="svgwrap">%s</div>' % workflow_svg(transitions, journey["id"]))
        out.append("<table><tr><th>From</th><th>To</th><th>Moved by</th><th>Rule</th></tr>%s</table>" % "".join(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(t["from"]), esc(t["to"]), esc(t["by"]), rule_link(t["ruleId"], rules_by_id, rule_pages))
            for t in transitions))
        out.append('<details><summary>Mermaid source - workflow (%s)</summary><pre>%s</pre></details>' % (key, esc(mermaid_workflow(transitions))))
    out.append("<details><summary>Mermaid source - journey flow</summary><pre>%s</pre></details>" % esc(mermaid_journey(journey)))
    return "".join(out)


def _rules_body(rules, stats, rule_pages, slugs):
    def options(values):
        return "".join('<option value="%s">%s</option>' % (esc(v), esc(v)) for v in values)
    modules = sorted({r["module"] for r in rules})
    out = ["<h2>All rules</h2>",
           '<div class="filters" role="search"><input id="f-q" type="search" placeholder="Search text" aria-label="Search rules" oninput="applyFilters()">',
           '<select id="f-cat" aria-label="Category" onchange="applyFilters()"><option value="">All categories</option>%s</select>' % options(CATEGORY_IDS),
           '<select id="f-mod" aria-label="Module" onchange="applyFilters()"><option value="">All modules</option>%s</select>' % options(modules),
           '<select id="f-layer" aria-label="Layer" onchange="applyFilters()"><option value="">All layers</option>%s</select>' % options(LAYERS),
           '<select id="f-str" aria-label="Strength" onchange="applyFilters()"><option value="">All strengths</option>%s</select>' % options(["Authoritative", "UiOnly", "DbOnly", "Partial"]),
           '<select id="f-conf" aria-label="Confidence" onchange="applyFilters()"><option value="">All confidence</option>%s</select>' % options(["High", "Medium", "Low"]),
           '<select id="f-rev" aria-label="Review status" onchange="applyFilters()"><option value="">All review status</option>%s</select>' % options(["Unreviewed", "Approved", "ChangesRequested"]),
           '<span id="f-count" class="sub" aria-live="polite">%d rule(s) shown</span></div>' % len(rules),
           '<table><thead><tr><th>ID</th><th>Category</th><th>Module</th><th>Title and summary</th><th>Layers</th><th>Strength</th><th>Confidence</th><th>Review</th><th>SME</th><th>Source</th></tr></thead><tbody>']
    for rule in rules:
        target = rule_pages.get(rule["id"], "index.html")
        out.append('<tr class="rrow" data-cat="%s" data-mod="%s" data-layer="%s" data-conf="%s" data-rev="%s" data-str="%s">'
                   '<td><a href="%s#%s">%s</a></td><td>%s</td><td>%s</td>'
                   '<td><b>%s</b><div class="biz">%s</div><div class="tech"><details><summary>Statement</summary>%s</details></div></td>'
                   '<td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="tech">%s</td></tr>' % (
                       esc(rule["category"]), esc(rule["module"]), esc("|".join(rule_layers(rule))), esc(rule.get("confidence")),
                       esc(review_status(rule)), esc(rule_strength(rule)), esc(target), esc(rule["id"]), esc(rule["id"]),
                       cat_badge(rule["category"]), esc(rule["module"]), esc(rule["title"]), esc(rule["plainSummary"]), esc(rule["statement"]),
                       "".join(badge(layer, "outline") for layer in rule_layers(rule)), strength_badge(rule), esc(rule.get("confidence")),
                       review_badge(rule), confirm_badge(rule), source_cell(rule)))
    out.append("</tbody></table>")
    return "".join(out)


def _index_body(data, stats, journeys, slugs, rules_by_id, rule_pages, version, generated):
    context = data["context"]
    out = ['<div class="banner"><b>Honest limits.</b> %s</div>' % esc(HONEST_LIMITS)]
    total = stats["rules"]
    if total and stats["approved"] < total:
        out.append('<div class="banner info"><b>Draft status:</b> %d of %d rule(s) independently reviewed (%s%%); %d of %d confirmed by an SME (%s%%). '
                   'Unreviewed rules are marked in every table and card.</div>' % (stats["approved"], total, stats["reviewedPct"],
                                                                                 stats["confirmed"], total, stats["confirmedPct"]))
    findings = len(stats["hidden"]) + len(stats["uiOnly"]) + len(stats["conflicts"])
    out.append('<h2>Overview</h2><div class="cards">%s%s%s%s%s%s</div>' % (
        card("Journeys", stats["journeys"], "blue"), card("Active rules", total, "blue", "%d retired" % stats["retired"] if stats["retired"] else ""),
        card("Independently reviewed", "%s%%" % stats["reviewedPct"], "ok" if total and stats["approved"] == total else "warn",
             "%d approved, %d changes requested, %d unreviewed" % (stats["approved"], stats["changesRequested"], stats["unreviewed"])),
        card("SME confirmed", "%s%%" % stats["confirmedPct"], "ok" if total and stats["confirmed"] == total else "warn",
             "%d confirmed, %d disputed" % (stats["confirmed"], stats["disputed"])),
        card("Findings", findings, "bad" if findings else "ok", "hidden, UI-only and conflicting rules"),
        card("Open questions", len(stats["openQuestions"]), "warn" if stats["openQuestions"] else "ok")))
    out.append('<div class="minicards">%s</div>' % "".join(
        '<div class="mini" style="border-left-color:%s"><b>%d</b>%s %s</div>' % (CAT_COLOURS[i], stats["byCategory"][c], CATEGORY_CODE[c], esc(CATEGORY_SHORT[c]))
        for i, c in enumerate(CATEGORY_IDS)))

    out.append("<h2>Journeys</h2>")
    if journeys:
        rows = []
        for journey in journeys:
            jr = [r for r in active_rules(data["rules"]) if journey["id"] in (r.get("journeyIds") or [])]
            approved = sum(1 for r in jr if review_status(r) == "Approved")
            gaps = len(step_gaps(journey, rules_by_id))
            rows.append('<tr><td><a href="journey-%s.html">%s</a><div class="sub">%s</div></td><td class="num">%d</td><td class="num">%d</td><td class="num">%d / %d</td><td class="num">%s</td></tr>' % (
                esc(slugs[journey["id"]]), esc(journey["name"]), esc(journey["id"]), len(journey.get("steps", [])), len(jr), approved, len(jr),
                ("%d step(s) with no rules or note" % gaps) if gaps else "all steps covered"))
        out.append("<table><tr><th>Journey</th><th>Steps</th><th>Rules</th><th>Reviewed</th><th>Completeness</th></tr>%s</table>" % "".join(rows))
    else:
        out.append('<div class="att">No journeys saved yet.</div>')

    out.append("<h2>Category coverage matrix</h2><p class=\"sub\">Every cell is shown. \"none found - confirm\" means no rule was recorded for that module and category: it is an absence to confirm with an SME, not proof that no such rule exists.</p>")
    head = "".join('<th title="%s">%d %s</th>' % (esc(CATEGORY_NAME[c]), CATEGORY_NO[c], esc(CATEGORY_SHORT[c])) for c in CATEGORY_IDS)
    rows = []
    for module in stats["modules"]:
        cells = []
        for c in CATEGORY_IDS:
            n = stats["matrix"][module][c]
            cells.append('<td class="num">%d</td>' % n if n else '<td class="none">none found - confirm</td>')
        rows.append("<tr><th scope=\"row\" style=\"background:#fff;color:#000\">%s</th>%s<td class=\"num\"><b>%d</b></td></tr>" % (
            esc(module), "".join(cells), sum(stats["matrix"][module].values())))
    rows.append("<tr><th scope=\"row\" style=\"background:#eee;color:#000\">Total</th>%s<td class=\"num\"><b>%d</b></td></tr>" % (
        "".join('<td class="num"><b>%d</b></td>' % stats["byCategory"][c] for c in CATEGORY_IDS), total))
    out.append("<table><tr><th>Module</th>%s<th>Total</th></tr>%s</table>" % (head, "".join(rows)))

    out.append('<h2>Enforcement layers and strength</h2><div class="two"><div class="panel"><h3>By layer (rules enforced in each layer)</h3>%s</div>'
               '<div class="panel"><h3>By overall strength</h3>%s<p class="sub">UI only = not authoritative. DB only = hidden rule. Partial = enforced but not authoritatively in one place.</p></div></div>' % (
                   "".join(bar_row(layer, stats["layers"].get(layer, 0), total) for layer in LAYERS),
                   "".join(bar_row(STRENGTH_LABEL[s], stats["strengths"][s], total, {"Authoritative": "#00703c", "UiOnly": "#d4351c"}.get(s, "#a14a00"))
                           for s in ("Authoritative", "Partial", "UiOnly", "DbOnly"))))

    def rule_rows(items, extra=lambda r: ""):
        return "".join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td><code>%s</code></td>%s</tr>' % (
            rule_link(r["id"], rules_by_id, rule_pages), cat_badge(r["category"]), esc(r["module"]), esc(r["title"]), esc("; ".join(
                ref_text(e.get("sourceRef")) for e in r.get("enforcement", []))), extra(r)) for r in items)
    out.append("<h2>Hidden rules (database only)</h2>")
    out.append(("<table><tr><th>ID</th><th>Category</th><th>Module</th><th>Title</th><th>Source</th></tr>%s</table>" % rule_rows(stats["hidden"]))
               if stats["hidden"] else '<div class="att green">None recorded.</div>')
    out.append("<h2>UI-only rules (not authoritative)</h2>")
    out.append(("<table><tr><th>ID</th><th>Category</th><th>Module</th><th>Title</th><th>Source</th></tr>%s</table>" % rule_rows(stats["uiOnly"]))
               if stats["uiOnly"] else '<div class="att green">None recorded.</div>')
    out.append("<h2>Conflicting enforcement</h2>")
    if stats["conflicts"]:
        out.append("<table><tr><th>Rule</th><th>Module</th><th>Conflict</th><th>Detail</th></tr>%s</table>" % "".join(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (rule_link(r["id"], rules_by_id, rule_pages), esc(r["module"]),
                                                                       esc(c.get("description")), esc(c.get("detail", ""))) for r, c in stats["conflicts"]))
    else:
        out.append('<div class="att green">None recorded.</div>')

    if stats["hasLegacy"]:
        out.append("<h2>Legacy parity</h2><div class=\"panel\">%s<p class=\"sub\">\"Not assessed / n.a.\" means no parity status was recorded for the rule.</p></div>" % "".join(
            bar_row({"NotApplicable": "Not assessed / n.a."}.get(s, s), stats["parity"].get(s, 0), total, "#00703c" if s == "Same" else "#a14a00")
            for s in ("Same", "Differs", "MissingInNew", "NewOnly", "NotApplicable")))
        if stats["parityDiffs"]:
            out.append("<table><tr><th>ID</th><th>Category</th><th>Module</th><th>Title</th><th>Source</th><th>Parity</th><th>Note</th></tr>%s</table>" % rule_rows(
                stats["parityDiffs"], lambda r: "<td>%s</td><td>%s</td>" % (esc((r.get("legacy") or {}).get("status")), esc((r.get("legacy") or {}).get("note", "")))))

    out.append("<h2>Coverage ledger</h2><p class=\"sub\">What was examined versus what exists. The ledger is the main control against silent gaps.</p>")
    ledger = data["ledger"]
    if ledger:
        areas = {}
        for entry in ledger:
            areas.setdefault(entry.get("area"), {}).setdefault(entry.get("status"), 0)
            areas[entry.get("area")][entry.get("status")] += 1
        out.append("<table><tr><th>Area</th><th>Examined</th><th>Skipped</th><th>Not applicable</th><th>Pending</th></tr>%s</table>" % "".join(
            "<tr><td>%s</td>%s</tr>" % (esc(area), "".join('<td class="num">%d</td>' % counts.get(s, 0) for s in ("Examined", "Skipped", "NotApplicable", "Pending")))
            for area, counts in areas.items()))
        skipped = [e for e in ledger if e.get("status") in ("Skipped", "NotApplicable", "Pending")]
        if skipped:
            out.append("<h3>Skipped, not applicable and pending items</h3><table><tr><th>Area</th><th>Kind</th><th>Path</th><th>Status</th><th>Reason</th></tr>%s</table>" % "".join(
                "<tr><td>%s</td><td>%s</td><td><code>%s</code></td><td>%s</td><td>%s</td></tr>" % (esc(e.get("area")), esc(e.get("kind")), esc(e.get("path")),
                                                                                               esc(e.get("status")), esc(e.get("reason", ""))) for e in skipped))
    else:
        out.append('<div class="att red">The coverage ledger is empty. Coverage cannot be assessed.</div>')

    reviews = context.get("coverageReviews") or []
    out.append("<h2>Reviewer coverage verdicts</h2>")
    out.append(("<table><tr><th>Scope</th><th>Verdict</th><th>Sample</th><th>By</th><th>At</th><th>Notes</th></tr>%s</table>" % "".join(
        "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(r.get("scope")), esc(r.get("status")), esc(r.get("sample", "")), esc(r.get("by")),
                                                                                    esc(r.get("at")), esc(r.get("notes", ""))) for r in reviews))
               if reviews else '<div class="att">No coverage review recorded yet.</div>')

    out.append("<h2>Open questions</h2>")
    if stats["openQuestions"]:
        out.append("<table><tr><th>Id</th><th>From</th><th>Module</th><th>Rule</th><th>Question</th></tr>%s</table>" % "".join(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (esc(q["id"]), esc(q["source"]), esc(q.get("module") or ""),
                                                                              rule_link(q["ruleId"], rules_by_id, rule_pages) if q.get("ruleId") else "", esc(q["text"]))
            for q in stats["openQuestions"]))
    else:
        out.append('<div class="att green">None recorded.</div>')
    out.append('<h2>Scope</h2><p class="sub">Target: %s &middot; Legacy: %s &middot; Documents: %s &middot; Stack: %s</p>' % (
        esc(", ".join(context.get("targetCodebasePaths") or []) or "-"), esc(context.get("legacyCodebasePath") or "-"),
        esc(", ".join(context.get("documents") or []) or "-"), esc(", ".join(context.get("stack") or []) or "-")))
    return "".join(out)


def build_markdown(data, stats, journeys, rules, rules_by_id, version, generated, built_by):
    context = data["context"]
    md = ["# Business rules - %s" % context.get("project"), "",
          "Report v%s, generated %s by %s (operator: %s)." % (version, generated, built_by, context.get("operator")), "",
          "> **Honest limits.** " + HONEST_LIMITS, "",
          "## Summary", "",
          "- Journeys: %d" % stats["journeys"], "- Active rules: %d" % stats["rules"],
          "- Independently reviewed: %d of %d (%s%%)" % (stats["approved"], stats["rules"], stats["reviewedPct"]),
          "- SME confirmed: %d of %d (%s%%)" % (stats["confirmed"], stats["rules"], stats["confirmedPct"]),
          "- Hidden (DB only): %d; UI only: %d; conflicts: %d" % (len(stats["hidden"]), len(stats["uiOnly"]), len(stats["conflicts"])), "",
          "| Category | Rules |", "|---|---|"]
    md += ["| %d %s | %d |" % (CATEGORY_NO[c], CATEGORY_NAME[c], stats["byCategory"][c]) for c in CATEGORY_IDS]
    md += ["", "## Category coverage matrix", "", "| Module | " + " | ".join(CATEGORY_SHORT[c] for c in CATEGORY_IDS) + " |",
           "|---|" + "---|" * len(CATEGORY_IDS)]
    for module in stats["modules"]:
        md.append("| %s | %s |" % (module, " | ".join(str(stats["matrix"][module][c]) if stats["matrix"][module][c] else "none found - confirm" for c in CATEGORY_IDS)))
    md.append("")

    def block(rule):
        review = review_status(rule)
        lines = ["#### %s - %s" % (rule["id"], rule["title"]), "",
                 "*%s; module %s; impact %s; confidence %s; review: %s; SME: %s*" % (
                     CATEGORY_NAME[rule["category"]], rule["module"], rule.get("impact"), rule.get("confidence"), review,
                     confirmation_status(rule).replace("None", "not confirmed")), "",
                 "- **Plain language:** %s" % rule["plainSummary"], "- **Statement:** %s" % rule["statement"]]
        if rule.get("formula"):
            lines.append("- **Formula:** `%s`" % rule["formula"])
        for key in ("thresholds", "constants"):
            for name, value in (rule.get(key) or {}).items():
                lines.append("- **%s %s:** `%s`" % (key[:-1].capitalize() if key == "constants" else "Threshold", name, value))
        for message in rule.get("messages") or []:
            lines.append("- **Message:** `%s`" % message)
        if rule.get("statusTransition"):
            t = rule["statusTransition"]
            lines.append("- **Transition:** %s -> %s by %s" % (t.get("from"), t.get("to"), t.get("by")))
        for entry in rule.get("enforcement", []) or []:
            lines.append("- **Enforced in %s (%s):** `%s`" % (entry.get("layer"), entry.get("strength"), ref_text(entry.get("sourceRef"))))
        for conflict in rule.get("conflicts") or []:
            lines.append("- **Conflict:** %s" % conflict.get("description"))
        return lines + [""]

    md.append("## Journeys")
    shown = set()
    for journey in journeys:
        md += ["", "### %s (%s)" % (journey["name"], journey["id"]), ""]
        if journey.get("description"):
            md += [journey["description"], ""]
        for index, step in enumerate(journey.get("steps", []), start=1):
            md += ["#### Step %d: %s (%s, %s)" % (index, step.get("name"), step.get("actor"), step.get("module")), ""]
            step_rules = [rules_by_id[r] for r in step.get("ruleIds", []) if r in rules_by_id and rules_by_id[r].get("status", "Active") != "Retired"]
            if not step_rules:
                md += ["_No rules %s._" % ("found: " + step["noRulesNote"] if step.get("noRulesNote") else "recorded yet"), ""]
            for rule in step_rules:
                shown.add(rule["id"])
                md += block(rule)
        md += ["```mermaid", mermaid_journey(journey), "```", ""]
        transitions = workflow_transitions([r for r in rules if journey["id"] in (r.get("journeyIds") or [])])
        if transitions:
            md += ["```mermaid", mermaid_workflow(transitions), "```", ""]
    others = [r for r in rules if r["id"] not in shown]
    if others:
        md += ["## Rules not tied to a journey step", ""]
        for rule in others:
            md += block(rule)
    md += ["## Findings", ""]
    for title, items in (("Hidden rules (DB only)", stats["hidden"]), ("UI-only rules", stats["uiOnly"])):
        md.append("**%s:** %s" % (title, ", ".join(r["id"] for r in items) or "none recorded"))
    md += ["", "**Conflicts:** " + ("; ".join("%s: %s" % (r["id"], c.get("description")) for r, c in stats["conflicts"]) or "none recorded"), ""]
    md += ["## Coverage ledger", "", "| Area | Kind | Path | Status | Reason |", "|---|---|---|---|---|"]
    md += ["| %s | %s | `%s` | %s | %s |" % (e.get("area"), e.get("kind"), e.get("path"), e.get("status"), e.get("reason", "")) for e in data["ledger"]]
    md += ["", "## Open questions", ""]
    md += ["- [%s] %s%s" % (q["source"], q["text"], (" (%s)" % q["ruleId"]) if q.get("ruleId") else "") for q in stats["openQuestions"]] or ["- none recorded"]
    return "\n".join(md) + "\n"
