"""Turn the deterministic macro analysis into a coaching narrative (Hebrew or English).

The LLM only ever sees the small digests/findings assembled here — never raw
transcripts — so the analysis stays cheap. If the `anthropic` package or an API key is
unavailable, a deterministic template is used instead, so the report always renders.

Everything here is bilingual: pass lang="he" or lang="en" and the whole narrative
(system prompt, category names, examples, scaffolding) renders in that language.
"""

from __future__ import annotations

import os
from collections import Counter

from ..detectors import Finding
from .cluster import WorkThread
from .rework_detector import ReworkFinding

_MODEL = "claude-sonnet-4-6"  # balanced: macro analysis needs reasoning, runs once/month

_SYSTEM = {
    "he": (
        "אתה מאמן FinOps לצוותי פיתוח שמשתמשים ב-Claude Code. "
        "אתה מקבל סיכום עובדתי של חודש עבודה של מפתח, עם פירוט של כל דפוסי הבזבוז שזוהו. "
        "כתוב הערת אימון **מפורטת** **בעברית בלבד** (עד ~400 מילים) שמכסה את **כל** הדפוסים "
        "שמופיעים בסיכום — לא רק אחד. לכל דפוס תן: כותרת קצרה, הסבר במילים פשוטות מה הבעיה "
        "ולמה היא עולה, דוגמה קונקרטית עם המספרים האמיתיים מהסיכום, ומה לעשות אחרת. "
        "סדר את הדפוסים מהמשמעותי (היקר) לפחות. תרגם כל פרט לעברית (אל תשאיר משפטים באנגלית), "
        "ואל תמציא עובדות מעבר לסיכום או תצטט מזהי-סשן ארוכים. "
        "אם הסיכום כולל 'פרומפטים אמיתיים', הוסף בסוף פרק בשם '## דוגמאות מהצ'אט שלך' — "
        "בחר 2–4 פרומפטים אמיתיים, **צטט כל אחד מילה במילה**, הסבר בקצרה מה היה חסר או מעורפל "
        "בו ולמה זה גרם להלוך-ושוב, ותן **ניסוח משופר קונקרטי** שהמפתח יכול היה לכתוב במקום. "
        "היה אדיב ומעשי, לא שיפוטי. סיים בהמלצה אחת ממוקדת לחודש הבא."
    ),
    "en": (
        "You are a FinOps coach for engineering teams using Claude Code. "
        "You receive a factual summary of a developer's month, detailing every waste "
        "pattern found. Write a **detailed** coaching note **in English only** (up to ~400 "
        "words) that covers **all** the patterns in the summary — not just one. For each "
        "pattern give: a short heading, a plain-language explanation of the problem and why "
        "it costs, a concrete example with the real numbers from the summary, and what to do "
        "differently. Order the patterns from most significant (costly) to least. Do not "
        "invent facts beyond the summary and do not quote long session ids. "
        "If the summary includes 'real prompts', add a final section titled "
        "'## Examples from your chat' — pick 2–4 real prompts, **quote each verbatim**, "
        "briefly explain what was missing or vague and why it caused back-and-forth, and give "
        "a **concrete improved rewrite** the developer could have written instead. "
        "Be kind and practical, not judgmental. End with one focused recommendation for next month."
    ),
}

# Human-readable category name per language. Also used by the report/dashboard labels.
CATEGORY_LABELS = {
    "he": {
        "redundant_reads": "קריאה חוזרת של אותו קובץ",
        "bloated_reads": "קריאת קבצים נפוחה",
        "cache_busting": "החלפת מודל באמצע ששוברת את ה-cache",
        "unused_cache": "cache שפג בזמן הפסקות",
        "stale_context": "קונטקסט מיושן שלא קוצר",
        "claude_md_bloat": "CLAUDE.md מנופח",
        "high_churn": "קובץ שנכתב שוב ושוב — ניסוי וטעייה",
    },
    "en": {
        "redundant_reads": "Re-reading the same file",
        "bloated_reads": "Oversized reads & context dumps",
        "cache_busting": "Mid-session model switch (cache busting)",
        "unused_cache": "Cache expired during pauses",
        "stale_context": "Stale context never compacted",
        "claude_md_bloat": "Bloated CLAUDE.md",
        "high_churn": "A file rewritten over and over — trial-and-error",
    },
}


def _label(category: str, lang: str) -> str:
    return CATEGORY_LABELS.get(lang, CATEGORY_LABELS["en"]).get(category, category)


def _example_finding(findings: list[Finding], category: str) -> Finding:
    """The costliest concrete finding inside a category — the illustrative example."""
    in_category = [f for f in findings if f.category == category]
    return max(in_category, key=lambda f: f.wasted_usd)


def _category_breakdown(findings: list[Finding]) -> list[tuple[str, int, float, Finding]]:
    """Every category present, as (category, count, total_usd, costliest_example),
    ordered by total dollar impact (most significant first)."""
    counts = Counter(f.category for f in findings)
    usd: dict[str, float] = {}
    for f in findings:
        usd[f.category] = usd.get(f.category, 0.0) + f.wasted_usd
    rows = [(cat, counts[cat], usd[cat], _example_finding(findings, cat)) for cat in counts]
    rows.sort(key=lambda r: r[2], reverse=True)
    return rows


def _example_he(finding: Finding, session_labels: dict[str, str]) -> str:
    m = finding.meta
    toks = f"{finding.wasted_tokens:,}"
    usd = f"${finding.wasted_usd:.2f}"
    where = session_labels.get(finding.session_id, "")
    in_s = f" (בסשן '{where}')" if where else ""

    if finding.category == "redundant_reads" and m.get("file"):
        return (
            f"הקובץ `{m['file']}` נקרא מחדש {m.get('count', '')} פעמים באותו סשן{in_s} "
            f"**בלי שהשתנה בין הקריאות**. כל קריאה כזו מזריקה שוב את אותו תוכן בדיוק לקונטקסט — "
            f"בזבוז של בערך {toks} טוקנים ({usd}). מאחר שהתוכן זהה למה שכבר נמצא בקונטקסט, "
            f"קריאה אחת מספיקה; ואחרי עריכה שאתה עצמך עשית, האזור המעודכן כבר חוזר מ-Edit — "
            f"אין צורך לקרוא שוב."
        )
    if finding.category == "high_churn":
        return (
            f"הקובץ `{m.get('file', '')}` נערך {m.get('edits', '')} פעמים באותו סשן{in_s} — "
            f"דפוס מובהק של ניסוי-וטעייה. כשקובץ נכתב מחדש עשרות או מאות פעמים, כמעט תמיד "
            f"הדרישות לא היו ברורות מספיק מראש או שהסוכן נתקע בלולאה. זה לא רק ~{toks} טוקנים "
            f"({usd}) — זה בעיקר זמן ועבודה. מעבר תכנון קצר (`/plan`) או spec ברור לפני שמתחילים, "
            f"וצעד התערבות כשרואים את ה-churn, מצמצמים את זה דרמטית."
        )
    if finding.category == "stale_context":
        turns = m.get("turns")
        over = m.get("turns_over")
        detail = f"סשן ארוך ({turns} תורים){in_s}" if turns else f"סשן ארוך{in_s}"
        over_txt = f" ב-{over} תורים" if over else ""
        return (
            f"{detail} גרר קונטקסט גדול מאוד{over_txt} בלי שעבר `/compact` — כל תור משלם מחדש "
            f"על ההיסטוריה הישנה, בערך {toks} טוקנים ({usd}). הרצת `/compact` בגבולות משימה "
            f"(או `/clear` במעבר בין משימות) הייתה חוסכת את רובם."
        )
    if finding.category == "bloated_reads":
        if m.get("dump"):
            return (
                f"פקודת shell (כמו `cat`/`grep -r`){in_s} שפכה לקונטקסט פלט ענק — בערך {toks} "
                f"טוקנים ({usd}). עדיף לסנן עם `head`/`grep` להתאמה ממוקדת במקום להציף הכל."
            )
        f = f"`{m['file']}`" if m.get("file") else "קובץ"
        return (
            f"קריאה של {f} שלם בלי הגבלה{in_s} משכה הרבה תוכן מיותר — בערך {toks} טוקנים ({usd}). "
            f"כדאי לקרוא עם offset/limit רק את החלק הרלוונטי."
        )
    if finding.category == "cache_busting":
        return (
            f"החלפת מודל באמצע הסשן{in_s} שברה את ה-cache והכריחה לכתוב מחדש את הקונטקסט — "
            f"בערך {toks} טוקנים ({usd}). עדיף להישאר על מודל אחד לכל אורך הסשן."
        )
    if finding.category == "unused_cache":
        pauses = m.get("pauses")
        p = f"{pauses} הפסקות" if pauses else "הפסקות"
        return (
            f"ה-cache פג במהלך {p} של 5–60 דקות{in_s} (פגישה, ארוחה, קפה). ה-cache חי רק 5 דקות, "
            f"אז בכל חזרה אחרי הפסקה הקונטקסט נכתב מחדש במחיר מלא במקום במחיר cache — בערך {toks} "
            f"טוקנים ({usd}). הפעלת TTL של שעה (`ENABLE_PROMPT_CACHING_1H=1`) הייתה שומרת אותו."
        )
    if finding.category == "claude_md_bloat":
        return (
            f"קובץ `CLAUDE.md` מנופח משולם בכל בקשה — בערך {toks} טוקנים ({usd}). "
            f"כדאי לקצר אותו לעיקר."
        )
    return f"דפוס '{_label(finding.category, 'he')}'{in_s} עלה בערך {toks} טוקנים ({usd})."


def _example_en(finding: Finding, session_labels: dict[str, str]) -> str:
    m = finding.meta
    toks = f"{finding.wasted_tokens:,}"
    usd = f"${finding.wasted_usd:.2f}"
    where = session_labels.get(finding.session_id, "")
    in_s = f" (in session '{where}')" if where else ""

    if finding.category == "redundant_reads" and m.get("file"):
        return (
            f"`{m['file']}` was re-read {m.get('count', '')}× in one session{in_s} "
            f"**with no change in between**. Each re-read re-injects the exact same content "
            f"already in context — about {toks} tokens ({usd}) wasted. One read is enough; and "
            f"after your own Edit, the updated region already comes back — no re-read needed."
        )
    if finding.category == "high_churn":
        return (
            f"`{m.get('file', '')}` was edited {m.get('edits', '')} times in one session{in_s} — "
            f"a clear trial-and-error pattern. When a file is rewritten dozens or hundreds of "
            f"times, the requirements usually weren't clear up front, or the agent got stuck. "
            f"Beyond ~{toks} tokens ({usd}), it's mostly lost time. A short `/plan` pass or a "
            f"clear spec before starting — and stepping in when you see the churn — cuts it sharply."
        )
    if finding.category == "stale_context":
        turns = m.get("turns")
        over = m.get("turns_over")
        detail = f"A long session ({turns} turns){in_s}" if turns else f"A long session{in_s}"
        over_txt = f" across {over} turns" if over else ""
        return (
            f"{detail} dragged a very large context{over_txt} without ever running `/compact` — "
            f"every turn re-pays for the old history, about {toks} tokens ({usd}). Running "
            f"`/compact` at task boundaries (or `/clear` when switching tasks) would have saved most."
        )
    if finding.category == "bloated_reads":
        if m.get("dump"):
            return (
                f"A shell command (like `cat`/`grep -r`){in_s} dumped a huge output into "
                f"context — about {toks} tokens ({usd}). Filter with `head`/`grep` to a targeted "
                f"match instead of dumping everything."
            )
        f = f"`{m['file']}`" if m.get("file") else "a file"
        return (
            f"Reading all of {f} with no limit{in_s} pulled in a lot of unneeded content — "
            f"about {toks} tokens ({usd}). Read with offset/limit to grab only the relevant part."
        )
    if finding.category == "cache_busting":
        return (
            f"Switching models mid-session{in_s} broke the cache and forced the context to be "
            f"rewritten — about {toks} tokens ({usd}). Better to stay on one model for the session."
        )
    if finding.category == "unused_cache":
        pauses = m.get("pauses")
        p = f"{pauses} pauses" if pauses else "pauses"
        return (
            f"The cache expired during {p} of 5–60 min{in_s} (meeting, meal, coffee). The cache "
            f"lives only 5 minutes, so each return after a break rewrites the context at full "
            f"price instead of cache price — about {toks} tokens ({usd}). A 1-hour TTL "
            f"(`ENABLE_PROMPT_CACHING_1H=1`) would keep it alive across short breaks."
        )
    if finding.category == "claude_md_bloat":
        return (
            f"A bloated `CLAUDE.md` is paid on every request — about {toks} tokens ({usd}). "
            f"Trim it to the essentials."
        )
    return f"Pattern '{_label(finding.category, 'en')}'{in_s} cost about {toks} tokens ({usd})."


def _example(finding: Finding, session_labels: dict[str, str], lang: str) -> str:
    return _example_he(finding, session_labels) if lang == "he" else _example_en(finding, session_labels)


# ---- localized scaffolding strings -----------------------------------------------

_T = {
    "he": {
        "facts_intro": "כל דפוסי הבזבוז שזוהו (מסודרים מהיקר לפחות), עם דוגמה לכל אחד:",
        "facts_rework": "עבודה שנבנתה-ונזרקה (הדפוס היקר ביותר):",
        "facts_threads": "חוטי העבודה הגדולים ביותר לפי עלות:",
        "facts_prompts": (
            "פרומפטים אמיתיים שהמפתח כתב בסשנים היקרים (לפרק 'דוגמאות מהצ'אט שלך' — "
            "צטט מילה במילה והצע ניסוח טוב יותר):"
        ),
        "fb_intro": "סקירה מפורטת של כל דפוסי הבזבוז שזוהו החודש, מהמשמעותי לפחות:",
        "fb_rework": "בנוסף — עבודה שנבנתה-ונזרקה (הדפוס היקר ביותר):",
        "fb_clean": "לא זוהה בזבוז משמעותי החודש — עבודה נקייה. המשך למקד פיצ'רים לפני שאתה מתחיל.",
        "fb_prompts_h": "## דוגמאות מהצ'אט שלך",
        "fb_prompts_intro": (
            "כמה פרומפטים אמיתיים שכתבת בסשנים היקרים. פרומפטים קצרים ומעורפלים מאלצים את הסוכן "
            "לנחש — לחקור, לשאול, ולתקן — וזה מייצר הלוך-ושוב יקר. כדאי לכלול בכל בקשה: מה קורה "
            "עכשיו, מה ציפית שיקרה, ומה המטרה:"
        ),
        "fb_prompts_note": "_(הפעל את ה-API עם ANTHROPIC_API_KEY לקבלת ניסוח משופר קונקרטי לכל פרומפט)_",
        "in_session": "בסשן",
        "cases": "מקרים",
    },
    "en": {
        "facts_intro": "All waste patterns found (most costly first), with an example of each:",
        "facts_rework": "Abandoned-and-rebuilt work (the most expensive pattern):",
        "facts_threads": "Largest work threads by cost:",
        "facts_prompts": (
            "Real prompts the developer wrote in the priciest sessions (for the 'Examples from "
            "your chat' section — quote verbatim and suggest a better phrasing):"
        ),
        "fb_intro": "A detailed review of every waste pattern found this month, most significant first:",
        "fb_rework": "Also — abandoned-and-rebuilt work (the most expensive pattern):",
        "fb_clean": "No significant waste this month — clean work. Keep scoping features before you start.",
        "fb_prompts_h": "## Examples from your chat",
        "fb_prompts_intro": (
            "A few real prompts you wrote in the priciest sessions. Short, vague prompts force the "
            "agent to guess — to investigate, ask, and correct — which creates costly back-and-forth. "
            "Include in each request: what's happening now, what you expected, and the goal:"
        ),
        "fb_prompts_note": "_(start the API with ANTHROPIC_API_KEY for a concrete improved rewrite of each prompt)_",
        "in_session": "in session",
        "cases": "findings",
    },
}


def _rework_line(rw: ReworkFinding, lang: str) -> str:
    files = ", ".join(rw.rewritten_files)
    if lang == "he":
        return (
            f"• ב'{rw.thread_label}' בנית {files} ואז כתבת אותו מחדש מאפס — בערך "
            f"{rw.wasted_tokens:,} טוקנים (${rw.wasted_usd:.2f}) הלכו על הגרסה שנזרקה. "
            f"מעבר תכנון קצר (`/plan`) לפני כל פיצ'ר היה תופס את הכיוון השגוי מוקדם."
        )
    return (
        f"• In '{rw.thread_label}' you built {files} then rewrote it from scratch — about "
        f"{rw.wasted_tokens:,} tokens (${rw.wasted_usd:.2f}) went into the discarded version. "
        f"A short `/plan` pass before each feature would catch the wrong direction early."
    )


def _recommendation(top_cat: str, lang: str) -> str:
    if lang == "he":
        return (
            f"**המלצה לחודש הבא:** הדפוס היקר ביותר הוא «{_label(top_cat, 'he')}» — "
            f"שם כדאי למקד את השיפור."
        )
    return (
        f"**Recommendation for next month:** the most expensive pattern is "
        f"«{_label(top_cat, 'en')}» — focus your improvement there."
    )


def _facts(
    threads: list[WorkThread],
    reworks: list[ReworkFinding],
    findings: list[Finding],
    session_labels: dict[str, str],
    prompt_samples: list[dict],
    lang: str,
) -> str:
    t = _T[lang]
    lines: list[str] = []

    breakdown = _category_breakdown(findings)
    if breakdown:
        lines.append(t["facts_intro"])
        for cat, n, usd, example in breakdown:
            lines.append("")
            lines.append(f"• {_label(cat, lang)} — {n} {t['cases']}, ${usd:.2f}:")
            lines.append(f"    {_example(example, session_labels, lang)}")

    if reworks:
        lines.append("")
        lines.append(t["facts_rework"])
        for rw in reworks:
            lines.append(_rework_line(rw, lang))

    if prompt_samples:
        lines.append("")
        lines.append(t["facts_prompts"])
        for ps in prompt_samples:
            lines.append(f"- {t['in_session']} '{ps['label']}' (${ps['cost']:.2f}):")
            for p in ps["prompts"]:
                lines.append(f'    "{p}"')

    lines.append("")
    lines.append(t["facts_threads"])
    for th in threads[:5]:
        lines.append(f"- '{th.label()}': {len(th.digests)} · {th.total_tokens:,} tok · ${th.total_cost_usd:.2f}")
    return "\n".join(lines)


def _fallback_narrative(
    threads: list[WorkThread],
    reworks: list[ReworkFinding],
    findings: list[Finding],
    session_labels: dict[str, str],
    prompt_samples: list[dict],
    lang: str,
) -> str:
    t = _T[lang]
    parts: list[str] = []
    breakdown = _category_breakdown(findings)

    if breakdown:
        parts.append(t["fb_intro"])
        for i, (cat, n, usd, example) in enumerate(breakdown, 1):
            parts.append("")
            parts.append(f"{i}. {_label(cat, lang)} — {n} {t['cases']}, ${usd:.2f}")
            parts.append(f"   {_example(example, session_labels, lang)}")

    if reworks:
        parts.append("")
        parts.append(t["fb_rework"])
        for rw in reworks:
            parts.append(_rework_line(rw, lang))

    if prompt_samples:
        parts.append("")
        parts.append(t["fb_prompts_h"])
        parts.append(t["fb_prompts_intro"])
        for ps in prompt_samples:
            parts.append(f"• {t['in_session']} '{ps['label']}':")
            for p in ps["prompts"][:3]:
                parts.append(f'    "{p}"')
        parts.append(t["fb_prompts_note"])

    if not breakdown and not reworks:
        parts.append(t["fb_clean"])
    elif breakdown:
        parts.append("")
        parts.append(_recommendation(breakdown[0][0], lang))

    return "\n".join(p for p in parts if p is not None).strip()


def strategic_narrative(
    threads: list[WorkThread],
    reworks: list[ReworkFinding],
    findings: list[Finding] | None = None,
    session_labels: dict[str, str] | None = None,
    prompt_samples: list[dict] | None = None,
    lang: str = "he",
    enable_llm: bool = True,
) -> tuple[str, bool]:
    """Return (narrative, used_llm). `lang` is 'he' or 'en'."""
    findings = findings or []
    session_labels = session_labels or {}
    prompt_samples = prompt_samples or []
    lang = lang if lang in ("he", "en") else "he"

    def _fb() -> str:
        return _fallback_narrative(
            threads, reworks, findings, session_labels, prompt_samples, lang
        )

    if not enable_llm or not os.environ.get("ANTHROPIC_API_KEY"):
        return _fb(), False
    try:
        import anthropic
    except ImportError:
        return _fb(), False

    try:
        client = anthropic.Anthropic()
        resp = client.messages.create(
            model=_MODEL,
            max_tokens=3072,
            system=_SYSTEM[lang],
            messages=[
                {
                    "role": "user",
                    "content": _facts(
                        threads, reworks, findings, session_labels, prompt_samples, lang
                    ),
                }
            ],
        )
        text = next((b.text for b in resp.content if b.type == "text"), "").strip()
        return (text or _fb()), bool(text)
    except Exception:
        return _fb(), False
