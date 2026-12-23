"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api, message, readable, type Change, type PatternMemory } from "@/lib/api";

export function MemoryView() {
  const [patterns, setPatterns] = useState<PatternMemory[]>([]);
  const [changes, setChanges] = useState<Change[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    Promise.all([api<PatternMemory[]>("memory"), api<Change[]>("changes")])
      .then(([p, c]) => { setPatterns(p); setChanges(c); setError(""); })
      .catch((e) => setError(message(e)));
  }, []);
  useEffect(load, [load]);

  return (
    <div className="grid gap-5">
      {error && <p role="alert" className="text-sm text-bad">{error}</p>}
      <Changes changes={changes} onAdded={load} />
      {patterns.map((p) => <Pattern key={p.pattern} memory={p} changes={changes} />)}
    </div>
  );
}

function Pattern({ memory: { pattern, rootCause, services, incidents, assessments }, changes }: { memory: PatternMemory; changes: Change[] }) {
  return (
    <section className="card" data-testid={`pattern-${pattern}`}>
      <h2 className="font-semibold first-letter:uppercase">{readable(pattern)}</h2>
      <p className="text-sm text-dim">{services.join(", ")} · {incidents.length} incident{incidents.length === 1 ? "" : "s"}</p>
      <p className="mt-1 text-sm">{rootCause}</p>
      <ul className="mt-3 divide-y divide-line">
        {assessments.map((a) => {
          const tried = incidents.filter((i) => i.mitigationId === a.mitigation.id);
          const change = changes.findLast((c) => c.component === a.mitigation.component);
          return (
            <li key={a.mitigation.id} className="grid gap-2 py-3 sm:grid-cols-[2fr_3fr_auto] sm:items-center">
              <div className="text-sm"><p className="font-medium">{a.mitigation.title}</p><p className="text-dim">{a.trend}</p></div>
              <ol className="flex flex-wrap items-center gap-1.5 text-xs" aria-label={`Attempts with ${a.mitigation.title}, oldest first`}>
                {tried.map((i, n) => (
                  <li key={i.id} className="flex items-center gap-1.5">
                    {change && i.date >= change.date && (n === 0 || tried[n - 1].date < change.date) && (
                      <span className="border-l-2 border-warn pl-1.5 text-warn" title={change.description}>{change.id}</span>
                    )}
                    <span
                      title={`${i.date}: ${i.outcome}, ${i.mttrMinutes} minutes`}
                      className={`rounded px-1.5 py-1 font-medium ${i.outcome === "success" ? "bg-good-soft text-good" : "bg-bad-soft text-bad"}`}
                    >
                      {i.outcome === "success" ? "✓" : "✕"} {i.id}
                    </span>
                  </li>
                ))}
                {!tried.length && <li className="text-dim">Suggested after {a.proposedBy.join(", ")}</li>}
              </ol>
              <p className="text-right text-lg font-bold">{a.confidence}%</p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Changes({ changes, onAdded }: { changes: Change[]; onAdded: () => void }) {
  const [error, setError] = useState("");
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      await api("changes", Object.fromEntries(new FormData(form)));
      form.reset();
      setError("");
      onAdded();
    } catch (e) {
      setError(message(e));
    }
  };
  return (
    <section className="card">
      <h2 className="font-semibold">System changes</h2>
      <p className="text-sm text-dim">After a change, older results for fixes on that component count for less.</p>
      <ul className="mt-2 text-sm leading-6">
        {changes.map((c) => <li key={c.id}><strong>{c.id}</strong> · {c.date} · {c.component}: {c.description}</li>)}
      </ul>
      <form className="mt-3 grid items-end gap-3 sm:grid-cols-[1fr_3fr_auto]" onSubmit={submit}>
        <label className="label">Component<input className="field" name="component" list="components" required maxLength={200} /></label>
        <datalist id="components">{["ingress", "database", "worker", "tls"].map((c) => <option key={c} value={c} />)}</datalist>
        <label className="label">What changed?<input className="field" name="description" required maxLength={2000} /></label>
        <button className="btn">Add change</button>
      </form>
      {error && <p role="alert" className="mt-2 text-sm text-bad">{error}</p>}
    </section>
  );
}
