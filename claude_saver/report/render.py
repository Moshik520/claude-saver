"""Render a Report to Markdown, self-contained HTML, and a JSON dict (for the API)."""

from __future__ import annotations

from dataclasses import asdict

from jinja2 import Template

from .aggregator import Report


# Localized UI strings for the standalone HTML/MD report.
_UI = {
    "he": {
        "dir": "rtl", "sessions": "סשנים", "cost": "עלות כוללת",
        "savings": "חיסכון פוטנציאלי", "clarity": "בהירות פרומפטים", "vague": "מעורפלים",
        "coaching": "אימון", "rework_h": "בזבוז אסטרטגי — עבודה שנבנתה ונזרקה",
        "waste_h": "בזבוז לפי קטגוריה", "expensive_h": "הסשנים היקרים ביותר",
        "category": "קטגוריה", "findings": "ממצאים", "tokens": "טוקנים", "cost_col": "עלות",
        "session": "סשן", "project": "פרויקט", "date": "תאריך", "turns": "תורים",
        "period": "תקופה", "generated": "הופק", "api_equiv": "עלויות שקולות-API",
        "rewritten": "נכתב מחדש מאפס",
    },
    "en": {
        "dir": "ltr", "sessions": "sessions", "cost": "total cost",
        "savings": "potential savings", "clarity": "prompt clarity", "vague": "vague",
        "coaching": "Coaching", "rework_h": "Strategic waste — abandoned & rebuilt work",
        "waste_h": "Waste by category", "expensive_h": "Most expensive sessions",
        "category": "Category", "findings": "Findings", "tokens": "Tokens", "cost_col": "Cost",
        "session": "Session", "project": "Project", "date": "Date", "turns": "Turns",
        "period": "Period", "generated": "generated", "api_equiv": "costs are API-equivalent",
        "rewritten": "Rewritten from scratch",
    },
}


def report_to_dict(report: Report) -> dict:
    """Plain-dict form for JSON serialization (FastAPI / dashboard)."""
    d = asdict(report)
    d["total_potential_savings_usd"] = report.total_potential_savings_usd
    d["savings_pct"] = report.savings_pct
    d["prompt_clarity_pct"] = report.prompt_clarity_pct
    return d


_MD = Template(
    """# ClaudeSaver report — {{ r.user }} ({{ r.period }})

_Generated {{ r.generated_at }}. Costs are API-equivalent (what this usage would cost at standard API rates)._

## Summary
- Sessions analyzed: **{{ r.session_count }}**
- Total tokens: **{{ "{:,}".format(r.total_tokens) }}**
- Total cost: **${{ "%.2f"|format(r.total_cost_usd) }}**
- Potential savings identified: **${{ "%.2f"|format(r.total_potential_savings_usd) }}** ({{ "%.0f"|format(r.savings_pct) }}% of spend)
- Prompt clarity: **{{ "%.0f"|format(r.prompt_clarity_pct) }}%** ({{ r.vague_prompts }} of {{ r.total_prompts }} prompts were vague)

## Coaching
{{ r.narrative }}
{% if not r.narrative_used_llm %}_(deterministic summary — set ANTHROPIC_API_KEY for an LLM-written note)_{% endif %}

{% if r.reworks %}## Strategic waste: abandoned & rebuilt work
{% for rw in r.reworks %}
### {{ rw.thread_label }}  —  ~${{ "%.2f"|format(rw.wasted_usd) }} on redone work
Rewritten from scratch: {{ rw.rewritten_files|join(", ") }}
{% for step in rw.timeline %}
- {{ step }}
{%- endfor %}
{% endfor %}
{% endif %}

## Waste by category (micro)
| Category | Findings | Wasted tokens | Wasted $ |
|---|--:|--:|--:|
{% for c in r.micro_categories -%}
| {{ c.label }} | {{ c.count }} | {{ "{:,}".format(c.wasted_tokens) }} | ${{ "%.2f"|format(c.wasted_usd) }} |
{% endfor %}

## Most expensive sessions
| Session | Project | Date | Turns | Tokens | Cost | Vague prompts |
|---|---|---|--:|--:|--:|--:|
{% for s in r.top_sessions -%}
| {{ s.label[:40] }} | {{ s.project[:24] }} | {{ s.started }} | {{ s.turns }} | {{ "{:,}".format(s.tokens) }} | ${{ "%.2f"|format(s.cost_usd) }} | {{ s.vague_prompts }}/{{ s.prompts }} |
{% endfor %}
"""
)


_HTML = Template(
    """<!doctype html>
<html lang="{{ r.lang }}" dir="{{ t.dir }}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ClaudeSaver — {{ r.user }} ({{ r.period }})</title>
<style>
 :root{--bg:#0f1117;--card:#171a23;--ink:#e6e8ee;--mut:#9aa3b2;--acc:#5b9dff;--warn:#f0a35e;--good:#5fd08a;}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);
   font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;padding:32px;max-width:1000px;margin:auto}
 h1{font-size:24px;margin:0 0 4px} h2{font-size:18px;margin:28px 0 12px;border-bottom:1px solid #2a2f3a;padding-bottom:6px}
 .sub{color:var(--mut);font-size:13px;margin-bottom:20px}
 .cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
 .card{background:var(--card);border:1px solid #232838;border-radius:10px;padding:14px}
 .card .n{font-size:22px;font-weight:700} .card .l{color:var(--mut);font-size:12px}
 .acc{color:var(--acc)} .warn{color:var(--warn)} .good{color:var(--good)}
 .note{background:var(--card);border-inline-start:3px solid var(--acc);border-radius:8px;padding:14px 16px;white-space:pre-wrap;line-height:1.7}
 table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}
 th,td{text-align:start;padding:8px 10px;border-bottom:1px solid #232838} td.n,th.n{text-align:end}
 .rework{background:var(--card);border:1px solid #3a2e22;border-radius:10px;padding:14px;margin-bottom:12px}
 .pill{display:inline-block;background:#232838;border-radius:20px;padding:2px 10px;font-size:11px;color:var(--mut)}
 code{background:#232838;border-radius:4px;padding:1px 5px}
</style></head><body>
<h1>ClaudeSaver — {{ r.user }}</h1>
<div class="sub">{{ t.period }}: {{ r.period }} · {{ t.generated }} {{ r.generated_at }} · {{ t.api_equiv }}</div>

<div class="cards">
 <div class="card"><div class="n">{{ r.session_count }}</div><div class="l">{{ t.sessions }}</div></div>
 <div class="card"><div class="n">${{ "%.0f"|format(r.total_cost_usd) }}</div><div class="l">{{ t.cost }}</div></div>
 <div class="card"><div class="n warn">${{ "%.0f"|format(r.total_potential_savings_usd) }}</div>
   <div class="l">{{ t.savings }} ({{ "%.0f"|format(r.savings_pct) }}%)</div></div>
 <div class="card"><div class="n {{ 'good' if r.prompt_clarity_pct >= 80 else 'warn' }}">{{ "%.0f"|format(r.prompt_clarity_pct) }}%</div>
   <div class="l">{{ t.clarity }} ({{ r.vague_prompts }}/{{ r.total_prompts }} {{ t.vague }})</div></div>
</div>

<h2>{{ t.coaching }}</h2>
<div class="note" dir="{{ t.dir }}">{{ r.narrative }}</div>

{% if r.reworks %}
<h2>{{ t.rework_h }}</h2>
{% for rw in r.reworks %}
<div class="rework">
  <strong>{{ rw.thread_label }}</strong> <span class="pill">~${{ "%.2f"|format(rw.wasted_usd) }}</span><br>
  <span class="sub">{{ t.rewritten }}: <code>{{ rw.rewritten_files|join("</code>, <code>") }}</code></span>
  <ul>{% for step in rw.timeline %}<li>{{ step }}</li>{% endfor %}</ul>
</div>
{% endfor %}
{% endif %}

<h2>{{ t.waste_h }}</h2>
<table><tr><th>{{ t.category }}</th><th class="n">{{ t.findings }}</th><th class="n">{{ t.tokens }}</th><th class="n">$</th></tr>
{% for c in r.micro_categories %}
<tr><td>{{ c.label }}</td><td class="n">{{ c.count }}</td>
<td class="n">{{ "{:,}".format(c.wasted_tokens) }}</td><td class="n">${{ "%.2f"|format(c.wasted_usd) }}</td></tr>
{% endfor %}</table>

<h2>{{ t.expensive_h }}</h2>
<table><tr><th>{{ t.session }}</th><th>{{ t.project }}</th><th>{{ t.date }}</th><th class="n">{{ t.turns }}</th><th class="n">{{ t.tokens }}</th><th class="n">{{ t.cost_col }}</th><th class="n">{{ t.vague }}</th></tr>
{% for s in r.top_sessions %}
<tr><td>{{ s.label[:40] }}</td><td>{{ s.project[:24] }}</td><td>{{ s.started }}</td>
<td class="n">{{ s.turns }}</td><td class="n">{{ "{:,}".format(s.tokens) }}</td><td class="n">${{ "%.2f"|format(s.cost_usd) }}</td>
<td class="n">{{ s.vague_prompts }}/{{ s.prompts }}</td></tr>
{% endfor %}</table>
</body></html>
"""
)


def render_markdown(report: Report) -> str:
    return _MD.render(r=report)


def render_html(report: Report) -> str:
    return _HTML.render(r=report, t=_UI.get(report.lang, _UI["en"]))
