import type { Diagnosis, Option, Recalled, TraceStep, Verdict } from "@/lib/api";
import { readable } from "@/lib/api";

const VERDICTS: Record<Verdict, { title: string; tone: string }> = {
  proven: { title: "Proven fix", tone: "bg-good-soft text-good" },
  tentative: { title: "Likely fix, limited evidence", tone: "bg-warn-soft text-warn" },
  untested: { title: "Untested idea", tone: "bg-warn-soft text-warn" },
  no_safe_fix: { title: "No safe fix in memory", tone: "bg-bad-soft text-bad" },
  novel: { title: "New kind of incident", tone: "bg-soft text-ink" },
  no_memory: { title: "Memory is off", tone: "bg-soft text-ink" },
};

export function VerdictCard({ diagnosis: d }: { diagnosis: Diagnosis }) {
  const verdict = VERDICTS[d.verdict];
  const chosen = d.options.find((o) => o.status === "recommended")?.assessment;
  return (
    <section className="card" aria-label="Diagnosis" data-testid="verdict">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className={`rounded-full px-3 py-1 font-semibold ${verdict.tone}`}>{verdict.title}</span>
        <span className="text-dim">Severity: {d.severity}</span>
        {d.pattern && <span className="text-dim">{readable(d.pattern)} · {Math.round(d.matchStrength * 100)}% similar</span>}
      </div>
      {chosen && (
        <div className="mt-4 flex items-start justify-between gap-6">
          <div>
            <h2 className="text-xl font-semibold">{chosen.mitigation.title}</h2>
            <ol className="mt-2 list-decimal pl-5 text-sm leading-6">
              {chosen.mitigation.steps.map((s) => <li key={s}>{s}</li>)}
            </ol>
          </div>
          <p className="shrink-0 text-right">
            <span className="block text-4xl font-bold" data-testid="confidence">{chosen.confidence}%</span>
            <span className="text-sm text-dim">confidence today</span>
          </p>
        </div>
      )}
      {!chosen && <h2 className="mt-4 text-lg font-semibold">Start with the basics</h2>}
      {d.checklist.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-sm leading-6">{d.checklist.map((c) => <li key={c}>{c}</li>)}</ul>
      )}
      <p className="mt-4 border-t border-line pt-3 text-sm leading-6">{d.summary}</p>
      {d.summarySource === "llm" && <p className="mt-1 text-xs text-dim">Wording by a language model. The decision is rule-based.</p>}
      {d.warnings.map((w) => <p key={w} className="mt-3 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{w}</p>)}
    </section>
  );
}

export function Options({ options }: { options: Option[] }) {
  if (!options.length) return null;
  const tone = { recommended: "text-good", vetoed: "text-bad", alternative: "text-dim" };
  const mark = { recommended: "✓ Recommended", vetoed: "✕ Vetoed", alternative: "Alternative" };
  return (
    <section className="card">
      <h2 className="font-semibold">Every fix considered</h2>
      <ul className="mt-2 divide-y divide-line">
        {options.map(({ assessment: a, status, reasons }) => (
          <li key={a.mitigation.id} className="py-3" data-testid={`option-${a.mitigation.id}`}>
            <div className="flex items-baseline justify-between gap-4">
              <span className="font-medium">{a.mitigation.title}</span>
              <span className={`shrink-0 text-sm font-semibold ${tone[status]}`}>{mark[status]}</span>
            </div>
            <p className="text-sm text-dim">
              {a.incidentIds.length ? `${a.successes} worked, ${a.failures} failed` : "Never tried"} · {a.confidence}% today
              {a.medianSuccessMinutes !== null && ` · about ${a.medianSuccessMinutes} min when it works`}
            </p>
            {reasons.map((r) => <p key={r} className="mt-1 text-sm">{r}</p>)}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Trace({ steps }: { steps: TraceStep[] }) {
  return (
    <section className="card" data-testid="trace">
      <h2 className="font-semibold">What each agent did</h2>
      <ol className="mt-3 grid gap-3 border-l-2 border-line pl-4">
        {steps.map((s, i) => (
          <li key={i} className="text-sm">
            <p className="flex justify-between gap-2">
              <span><strong className={s.data.vetoed ? "text-bad" : ""}>{s.agent}</strong> <span className="text-dim">{s.action}</span></span>
              <span className="shrink-0 text-xs text-dim">{s.durationMs.toFixed(1)} ms</span>
            </p>
            <p className="mt-0.5">{s.detail}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function Evidence({ recalled }: { recalled: Recalled[] }) {
  if (!recalled.length) return null;
  return (
    <section className="card">
      <h2 className="font-semibold">Most similar past incidents</h2>
      <ul className="mt-2 divide-y divide-line">
        {recalled.map((r) => (
          <li key={r.incidentId} className="py-3 text-sm">
            <p className="flex justify-between gap-2">
              <span className="font-medium">{r.incidentId} · {r.date}</span>
              <span className={r.outcome === "success" ? "text-good" : "text-bad"}>{r.outcome === "success" ? "✓ Worked" : "✕ Failed"}</span>
            </p>
            <p>{r.symptom}</p>
            <p className="text-dim">{Math.round(r.similarity * 100)}% similar{r.sharedTerms.length > 0 && ` · shared: ${r.sharedTerms.join(", ")}`}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
