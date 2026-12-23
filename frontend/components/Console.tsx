"use client";

import { useCallback, useEffect, useState } from "react";

import { DiagnoseView } from "@/components/DiagnoseView";
import { EvaluationView } from "@/components/EvaluationView";
import { MemoryView } from "@/components/MemoryView";
import { api, message, type Health } from "@/lib/api";

const TABS = ["Diagnose", "Memory", "Evaluation"] as const;

export function Console() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Diagnose");
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);

  const refresh = useCallback(() => {
    api<Health>("health")
      .then((h) => { setHealth(h); setError(""); })
      .catch((e) => setError(message(e)));
  }, []);
  useEffect(refresh, [refresh]);

  const reset = async () => {
    if (!window.confirm("Delete every recorded outcome and reload the sample incidents?")) return;
    try {
      await api("reset", {});
      setVersion((v) => v + 1);
      refresh();
    } catch (e) {
      setError(message(e));
    }
  };

  return (
    <div className="mx-auto max-w-6xl px-4 py-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">AfterMath</h1>
          <p className="text-sm text-dim">Incident response that learns from recorded outcomes</p>
        </div>
        {health && (
          <div className="flex flex-wrap items-center gap-3 text-sm text-dim">
            <span data-testid="memory-size">{health.incidents} incidents in memory</span>
            <span>{health.demoClock ? "Demo clock" : "Today"}: {health.today}</span>
            {health.canReset && <button className="btn-quiet" onClick={reset}>Reset sample data</button>}
          </div>
        )}
      </header>

      <nav className="mt-5 flex gap-1 border-b border-line" role="tablist" aria-label="Sections">
        {TABS.map((name) => (
          <button
            key={name} role="tab" aria-selected={tab === name} onClick={() => setTab(name)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${tab === name ? "border-accent text-accent" : "border-transparent text-dim hover:text-ink"}`}
          >
            {name}
          </button>
        ))}
      </nav>

      {error && (
        <p role="alert" className="mt-4 rounded-lg bg-bad-soft px-4 py-3 text-sm text-bad">
          {error} <button className="underline" onClick={refresh}>Try again</button>
        </p>
      )}
      <main className="mt-5" key={version}>
        <div hidden={tab !== "Diagnose"}><DiagnoseView onLearned={refresh} /></div>
        {tab === "Memory" && <MemoryView />}
        {tab === "Evaluation" && <EvaluationView />}
      </main>
    </div>
  );
}
