"use client";

import { useState, type FormEvent } from "react";

import { api, message, type Diagnosis, type Outcome, type OutcomeResult } from "@/lib/api";

const OTHER = "other";

interface Props {
  diagnosis: Diagnosis;
  result: OutcomeResult | null;
  onLearned: (result: OutcomeResult) => void;
  onRetry: (diagnosisId: string) => void;
}

export function OutcomeForm({ diagnosis, result, onLearned, onRetry }: Props) {
  const recommended = diagnosis.options.find((o) => o.status === "recommended");
  const [fix, setFix] = useState(recommended?.assessment.mitigation.id ?? OTHER);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (result) return <Learned result={result} onRetry={() => onRetry(diagnosis.id)} />;

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim() || undefined;
    setBusy(true);
    setError("");
    try {
      onLearned(await api<OutcomeResult>("outcomes", {
        diagnosisId: diagnosis.id,
        mitigationId: fix === OTHER ? undefined : fix,
        newFix: fix === OTHER ? text("newFix") : undefined,
        rootCause: text("rootCause"),
        outcome: form.get("outcome") as Outcome,
        mttrMinutes: Number(form.get("minutes")),
        notes: text("notes") ?? "",
      }));
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  };

  return (
    <form className="card grid gap-4" onSubmit={submit} aria-label="Record what happened">
      <div>
        <h2 className="font-semibold">Record what happened</h2>
        <p className="text-sm text-dim">The next diagnosis uses this straight away.</p>
      </div>
      <label className="label">Fix you applied
        <select className="field" value={fix} onChange={(e) => setFix(e.target.value)}>
          {diagnosis.options.map(({ assessment: { mitigation: m } }) => <option key={m.id} value={m.id}>{m.title}</option>)}
          <option value={OTHER}>Something else</option>
        </select>
      </label>
      {fix === OTHER && (
        <label className="label">Describe the fix
          <input className="field" name="newFix" required maxLength={2000} />
        </label>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <fieldset>
          <legend className="label">Did it work?</legend>
          <div className="mt-2 flex gap-5 text-sm">
            <label className="flex gap-2"><input type="radio" name="outcome" value="success" required />Yes</label>
            <label className="flex gap-2"><input type="radio" name="outcome" value="failure" />No</label>
          </div>
        </fieldset>
        <label className="label">Minutes spent
          <input className="field" name="minutes" type="number" min={1} max={10080} required />
        </label>
      </div>
      <label className="label">Root cause, if you know better
        <input className="field" name="rootCause" maxLength={2000} placeholder={diagnosis.rootCause ?? ""} />
      </label>
      <label className="label">Lesson for next time
        <input className="field" name="notes" maxLength={2000} />
      </label>
      {error && <p role="alert" className="text-sm text-bad">{error}</p>}
      <button className="btn justify-self-start" disabled={busy}>{busy ? "Saving…" : "Save outcome"}</button>
    </form>
  );
}

function Learned({ result: { incident, before, after }, onRetry }: { result: OutcomeResult; onRetry: () => void }) {
  const worked = incident.outcome === "success";
  return (
    <section className="card" role="status" data-testid="learned">
      <h2 className="font-semibold">Saved as {incident.id}</h2>
      <p className="mt-2 text-sm">{after.mitigation.title}</p>
      <p className="text-2xl font-bold">{before ? `${before.confidence}% → ` : ""}{after.confidence}%
        <span className="ml-2 text-sm font-normal text-dim">confidence</span></p>
      <div className="mt-4 flex flex-wrap gap-3">
        <button className="btn" onClick={onRetry}>{worked ? "Diagnose it again" : "What should I try next?"}</button>
        <a className="btn-quiet" href={`/api/incidents/${incident.id}/postmortem`} download={`${incident.id}.md`}>Download postmortem draft</a>
      </div>
    </section>
  );
}
