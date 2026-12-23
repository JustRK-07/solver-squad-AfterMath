"use client";

import { useEffect, useState } from "react";

import { api, message, type Evaluation } from "@/lib/api";

export function EvaluationView() {
  const [data, setData] = useState<Evaluation | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<Evaluation>("evaluation").then(setData).catch((e) => setError(message(e)));
  }, []);
  if (error) return <p role="alert" className="text-sm text-bad">{error}</p>;
  if (!data) return <p className="text-sm text-dim">Loading…</p>;

  const { simulation: s, matching: { test } } = data;
  const rows = Object.entries(s.policies);
  const longest = Math.max(...rows.map(([, r]) => r.attempts));
  return (
    <div className="grid gap-5">
      <section className="card" data-testid="simulation">
        <h2 className="font-semibold">Average fixes tried per incident (lower is better)</h2>
        <p className="text-sm text-dim">Simulated: {s.worlds} worlds of {s.incidents_per_world} incidents. Fixes stop working partway through.</p>
        <table className="mt-4 w-full text-sm">
          <thead className="text-left text-dim">
            <tr><th className="pb-2 font-medium">Approach</th><th className="w-2/5 pb-2 font-medium">Fixes tried</th><th className="pb-2 text-right font-medium">Right first time</th></tr>
          </thead>
          <tbody>
            {rows.map(([key, r]) => (
              <tr key={key} className={key === "aftermath" ? "font-semibold" : ""}>
                <td className="py-1.5 pr-4">{r.label}</td>
                <td className="py-1.5">
                  <span className="flex items-center gap-2">
                    <span className="h-3 rounded-r bg-accent" style={{ width: `${(r.attempts / longest) * 78}%`, opacity: key === "aftermath" ? 1 : 0.45 }} />
                    {r.attempts.toFixed(2)}
                  </span>
                </td>
                <td className="py-1.5 text-right">{Math.round(r.first_try * 100)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="card text-sm leading-6">
        <h2 className="font-semibold">Finding the right past incident</h2>
        <p>New wordings of known incidents: {test.correct} of {test.queries} matched correctly, {test.missed} treated as new, {test.wrong} matched wrongly.</p>
        <p>Real public outages unrelated to the sample data: {test.false_matches} of {test.real_outages} wrongly matched.</p>
      </section>
    </div>
  );
}
