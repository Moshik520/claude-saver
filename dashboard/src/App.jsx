import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const usd = (x) => `$${(x ?? 0).toFixed(2)}`;
const num = (x) => (x ?? 0).toLocaleString();

// UI strings per language.
const T = {
  he: {
    dir: "rtl",
    subtitle: "אימון על בזבוז טוקנים עבור",
    apiEquiv: "עלויות שקולות-API",
    modes: { all: "הכל", month: "חודש", range: "טווח תאריכים" },
    pickMonth: "בחר חודש…",
    loading: "טוען דוח…",
    sessions: "סשנים",
    totalCost: "עלות כוללת",
    savings: (p) => `חיסכון פוטנציאלי (${p}%)`,
    clarity: (v, t) => `בהירות פרומפטים (${v}/${t} מעורפלים)`,
    coaching: "אימון",
    reworkH: "עבודה שנבנתה ונזרקה",
    redone: "נעשה מחדש",
    rewritten: "נכתב מחדש מאפס",
    wasteH: "בזבוז לפי קטגוריה",
    expensiveH: "הסשנים היקרים ביותר",
    session: "סשן",
    date: "תאריך",
    turns: "תורים",
    tokens: "טוקנים",
    cost: "עלות",
    vague: "מעורפלים",
    detNote:
      "סיכום דטרמיניסטי — הפעל את ה-API עם ANTHROPIC_API_KEY (ו-?llm=true) לקבלת הערה שנכתבה על-ידי מודל",
  },
  en: {
    dir: "ltr",
    subtitle: "Token-waste coaching for",
    apiEquiv: "costs are API-equivalent",
    modes: { all: "All time", month: "Month", range: "Date range" },
    pickMonth: "Pick a month…",
    loading: "Loading report…",
    sessions: "sessions",
    totalCost: "total cost",
    savings: (p) => `potential savings (${p}%)`,
    clarity: (v, t) => `prompt clarity (${v}/${t} vague)`,
    coaching: "Coaching",
    reworkH: "Abandoned & rebuilt work",
    redone: "redone",
    rewritten: "Rewritten from scratch",
    wasteH: "Waste by category",
    expensiveH: "Most expensive sessions",
    session: "Session",
    date: "Date",
    turns: "Turns",
    tokens: "Tokens",
    cost: "Cost",
    vague: "Vague",
    detNote:
      "Deterministic summary — start the API with ANTHROPIC_API_KEY (and ?llm=true) for an LLM-written note",
  },
};

function Card({ label, value, accent }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
      <div className={`text-2xl font-bold ${accent ?? ""}`}>{value}</div>
      <div className="text-xs text-slate-400">{label}</div>
    </div>
  );
}

export default function App() {
  const [lang, setLang] = useState("he");
  const [months, setMonths] = useState([]);
  const [bounds, setBounds] = useState({ min: null, max: null });
  const [mode, setMode] = useState("all"); // "all" | "month" | "range"
  const [month, setMonth] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);

  const t = T[lang];

  useEffect(() => {
    fetch("/api/months")
      .then((r) => r.json())
      .then(setMonths)
      .catch(() => setMonths([]));
    fetch("/api/range")
      .then((r) => r.json())
      .then((b) => {
        setBounds(b);
        if (b.min) setStart(b.min);
        if (b.max) setEnd(b.max);
      })
      .catch(() => {});
  }, []);

  // Build the query for the active scope + language.
  const params = [`lang=${lang}`];
  if (mode === "month" && month) params.push(`month=${month}`);
  if (mode === "range") {
    if (start) params.push(`start=${start}`);
    if (end) params.push(`end=${end}`);
  }
  const query = `?${params.join("&")}`;

  useEffect(() => {
    setLoading(true);
    fetch(`/api/report${query}`)
      .then((r) => r.json())
      .then((d) => {
        setReport(d);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, [query]);

  const chartData =
    report?.micro_categories?.map((c) => ({
      name: c.label,
      usd: Number(c.wasted_usd.toFixed(2)),
    })) ?? [];

  return (
    <div dir={t.dir} className="mx-auto max-w-5xl p-8">
      <div className="mb-6 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">ClaudeSaver</h1>
          <p className="text-sm text-slate-400">
            {t.subtitle} {report?.user ?? "…"} ·{" "}
            <span className="text-slate-300">{report?.period ?? "…"}</span> · {t.apiEquiv}
          </p>
        </div>
        <div className="flex flex-col items-end gap-2">
          {/* Language toggle */}
          <div className="inline-flex overflow-hidden rounded-lg border border-slate-700">
            {[
              ["he", "עברית"],
              ["en", "EN"],
            ].map(([key, label]) => (
              <button
                key={key}
                onClick={() => setLang(key)}
                className={`px-3 py-1 text-sm ${
                  lang === key
                    ? "bg-emerald-600 text-white"
                    : "bg-slate-900 text-slate-300 hover:bg-slate-800"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Scope toggle */}
          <div className="inline-flex overflow-hidden rounded-lg border border-slate-700">
            {["all", "month", "range"].map((key) => (
              <button
                key={key}
                onClick={() => setMode(key)}
                className={`px-3 py-1.5 text-sm ${
                  mode === key
                    ? "bg-sky-600 text-white"
                    : "bg-slate-900 text-slate-300 hover:bg-slate-800"
                }`}
              >
                {t.modes[key]}
              </button>
            ))}
          </div>

          {mode === "month" && (
            <select
              value={month}
              onChange={(e) => setMonth(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm"
            >
              <option value="">{t.pickMonth}</option>
              {months.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          )}

          {mode === "range" && (
            <div className="flex items-center gap-2 text-sm" dir="ltr">
              <input
                type="date"
                value={start}
                min={bounds.min ?? undefined}
                max={end || bounds.max || undefined}
                onChange={(e) => setStart(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 [color-scheme:dark]"
              />
              <span className="text-slate-500">→</span>
              <input
                type="date"
                value={end}
                min={start || bounds.min || undefined}
                max={bounds.max ?? undefined}
                onChange={(e) => setEnd(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 [color-scheme:dark]"
              />
            </div>
          )}
        </div>
      </div>

      {loading || !report ? (
        <div className="text-slate-400">{t.loading}</div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Card label={t.sessions} value={report.session_count} />
            <Card label={t.totalCost} value={usd(report.total_cost_usd)} />
            <Card
              label={t.savings(Math.round(report.savings_pct))}
              value={usd(report.total_potential_savings_usd)}
              accent="text-amber-400"
            />
            <Card
              label={t.clarity(report.vague_prompts, report.total_prompts)}
              value={`${Math.round(report.prompt_clarity_pct ?? 100)}%`}
              accent={
                (report.prompt_clarity_pct ?? 100) >= 80
                  ? "text-emerald-400"
                  : "text-amber-400"
              }
            />
          </div>

          <section className="mt-8">
            <h2 className="mb-2 border-b border-slate-800 pb-1 text-lg font-semibold">
              {t.coaching}
            </h2>
            <div className="rounded-lg bg-slate-900 p-4 text-sm [border-inline-start:4px_solid_theme(colors.sky.500)]">
              <div className="whitespace-pre-wrap leading-relaxed">{report.narrative}</div>
              {!report.narrative_used_llm && (
                <div className="mt-2 text-xs text-slate-500">{t.detNote}</div>
              )}
            </div>
          </section>

          {report.reworks?.length > 0 && (
            <section className="mt-8">
              <h2 className="mb-2 border-b border-slate-800 pb-1 text-lg font-semibold">
                {t.reworkH}
              </h2>
              {report.reworks.map((rw) => (
                <div
                  key={rw.thread_id}
                  className="mb-3 rounded-xl border border-amber-900/60 bg-slate-900 p-4"
                >
                  <div className="flex items-center justify-between">
                    <strong>{rw.thread_label}</strong>
                    <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-xs text-amber-300">
                      ~{usd(rw.wasted_usd)} {t.redone}
                    </span>
                  </div>
                  <div className="mt-1 text-xs text-slate-400">
                    {t.rewritten}: {rw.rewritten_files.join(", ")}
                  </div>
                  <ul className="mt-2 list-disc ps-5 text-sm text-slate-300">
                    {rw.timeline.map((step, i) => (
                      <li key={i}>{step}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </section>
          )}

          <section className="mt-8">
            <h2 className="mb-2 border-b border-slate-800 pb-1 text-lg font-semibold">
              {t.wasteH}
            </h2>
            <div className="h-64 w-full rounded-xl border border-slate-800 bg-slate-900 p-3" dir="ltr">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} layout="vertical" margin={{ left: 40 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis type="number" stroke="#64748b" fontSize={11} />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={200}
                    stroke="#94a3b8"
                    fontSize={11}
                  />
                  <Tooltip
                    contentStyle={{ background: "#0f172a", border: "1px solid #334155" }}
                    formatter={(v) => usd(v)}
                  />
                  <Bar dataKey="usd" fill="#f0a35e" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="mt-8">
            <h2 className="mb-2 border-b border-slate-800 pb-1 text-lg font-semibold">
              {t.expensiveH}
            </h2>
            <table className="w-full text-sm">
              <thead className="text-slate-400">
                <tr className="border-b border-slate-800">
                  <th className="py-2 text-start">{t.session}</th>
                  <th className="text-start">{t.date}</th>
                  <th className="text-end">{t.turns}</th>
                  <th className="text-end">{t.tokens}</th>
                  <th className="text-end">{t.cost}</th>
                  <th className="text-end">{t.vague}</th>
                </tr>
              </thead>
              <tbody>
                {report.top_sessions.map((s) => (
                  <tr key={s.session_id} className="border-b border-slate-900">
                    <td className="py-2">{s.label.slice(0, 40)}</td>
                    <td>{s.started}</td>
                    <td className="text-end">{s.turns}</td>
                    <td className="text-end">{num(s.tokens)}</td>
                    <td className="text-end">{usd(s.cost_usd)}</td>
                    <td className="text-end">
                      {s.vague_prompts}/{s.prompts}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
    </div>
  );
}
