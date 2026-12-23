"use client";

import { useState } from "react";

import { Evidence, Options, Trace, VerdictCard } from "@/components/Diagnosis";
import { OutcomeForm } from "@/components/OutcomeForm";
import { api, message, type Diagnosis, type OutcomeResult } from "@/lib/api";

const SAMPLES = [
  { name: "Login 429s", service: "Auth Service", symptom: "Login 429 cascade during a traffic surge" },
  { name: "Worker out of memory", service: "Recommendation Worker", symptom: "Worker pods OOMKilled in a loop; job queue backing up" },
  { name: "Expired certificate", service: "API Gateway", symptom: "SSL handshake errors on every HTTPS call" },
  { name: "Never seen before", service: "Events", symptom: "Kafka partitions offline after a broker upgrade" },
];

export function DiagnoseView({ onLearned }: { onLearned: () => void }) {
  const [service, setService] = useState(SAMPLES[0].service);
  const [symptom, setSymptom] = useState(SAMPLES[0].symptom);
  const [useMemory, setUseMemory] = useState(true);
  const [diagnosis, setDiagnosis] = useState<Diagnosis | null>(null);
  const [result, setResult] = useState<OutcomeResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = async (input: { service: string; symptom: string; useMemory: boolean; continues?: string }) => {
    setBusy(true);
    setError("");
    try {
      setDiagnosis(await api<Diagnosis>("diagnose", input));
      setResult(null);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  };

  const learned = (r: OutcomeResult) => { setResult(r); onLearned(); };

  return (
    <div className="grid gap-5">
      <form
        className="card grid gap-4"
        onSubmit={(e) => { e.preventDefault(); void run({ service, symptom, useMemory }); }}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm text-dim">Try a sample:</span>
          {SAMPLES.map((s) => (
            <button
              key={s.name} type="button" className="btn-quiet" disabled={busy}
              onClick={() => { setService(s.service); setSymptom(s.symptom); void run({ ...s, useMemory }); }}
            >
              {s.name}
            </button>
          ))}
        </div>
        <div className="grid gap-4 md:grid-cols-[1fr_2fr]">
          <label className="label">Service
            <input className="field" required maxLength={200} value={service} onChange={(e) => setService(e.target.value)} />
          </label>
          <label className="label">What is going wrong?
            <input className="field" required maxLength={2000} value={symptom} onChange={(e) => setSymptom(e.target.value)} />
          </label>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={useMemory} onChange={(e) => setUseMemory(e.target.checked)} />
            Use memory of past incidents
          </label>
          <button className="btn" disabled={busy}>{busy ? "Diagnosing…" : "Diagnose"}</button>
        </div>
        {error && <p role="alert" className="text-sm text-bad">{error}</p>}
      </form>

      {diagnosis && (
        <div className="grid items-start gap-5 lg:grid-cols-[3fr_2fr]">
          <div className="grid gap-5">
            <VerdictCard diagnosis={diagnosis} />
            <Options options={diagnosis.options} />
            {diagnosis.useMemory && (
              <OutcomeForm
                key={diagnosis.id} diagnosis={diagnosis} result={result} onLearned={learned}
                onRetry={(continues) => void run({ service: diagnosis.service, symptom: diagnosis.symptom, useMemory: true, continues })}
              />
            )}
          </div>
          <div className="grid gap-5">
            <Trace steps={[...diagnosis.trace, ...(result?.trace ?? [])]} />
            <Evidence recalled={diagnosis.recalled} />
          </div>
        </div>
      )}
    </div>
  );
}
