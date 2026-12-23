/** Types mirror backend/app/models.py. */
export type Outcome = "success" | "failure";
export type Verdict = "proven" | "tentative" | "untested" | "no_safe_fix" | "novel" | "no_memory";

export interface Mitigation { id: string; title: string; steps: string[]; component: string }
export interface Incident {
  id: string; service: string; symptom: string; pattern: string; rootCause: string;
  mitigationId: string; outcome: Outcome; mttrMinutes: number; date: string; lesson: string;
}
export interface Assessment {
  mitigation: Mitigation; successes: number; failures: number; confidence: number;
  band: "high" | "medium" | "low";
  trend: "untested" | "improving" | "steady" | "weakening" | "failing";
  incidentIds: string[]; medianSuccessMinutes: number | null; proposedBy: string[];
}
export interface Option {
  assessment: Assessment; status: "recommended" | "vetoed" | "alternative"; reasons: string[];
}
export interface TraceStep { agent: string; action: string; detail: string; durationMs: number; data: { vetoed?: boolean } }
export interface Recalled {
  incidentId: string; service: string; symptom: string; outcome: Outcome; date: string;
  mttrMinutes: number; similarity: number; sharedTerms: string[];
}
export interface Diagnosis {
  id: string; service: string; symptom: string; useMemory: boolean; severity: string;
  signals: string[]; verdict: Verdict; pattern: string | null; matchStrength: number;
  rootCause: string | null; options: Option[]; recalled: Recalled[]; warnings: string[];
  summary: string; summarySource: "rules" | "llm"; checklist: string[]; trace: TraceStep[];
}
export interface OutcomeResult { incident: Incident; before: Assessment | null; after: Assessment; trace: TraceStep[] }
export interface PatternMemory { pattern: string; rootCause: string; services: string[]; incidents: Incident[]; assessments: Assessment[] }
export interface Change { id: string; date: string; component: string; description: string }
export interface Health { today: string; demoClock: boolean; incidents: number; languageModel: boolean; hindsight: boolean; canReset: boolean }
export interface PolicyResult { label: string; attempts: number; first_try: number; repeated_bad: number; after_change: number; extra_attempts_vs_full: number; extra_attempts_ci95: [number, number] }
export interface Split { queries: number; correct: number; wrong: number; missed: number; real_outages: number; false_matches: number }
export interface Evaluation {
  simulation: { worlds: number; incidents_per_world: number; policies: Record<string, PolicyResult> };
  matching: { dev: Split; test: Split };
}

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const reply = await fetch(`/api/${path}`, body === undefined ? undefined : {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!reply.ok) {
    const problem = (await reply.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(
      typeof problem?.detail === "string" ? problem.detail : "Check the highlighted values and try again.",
    );
  }
  return (await reply.json()) as T;
}

export const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");
export const readable = (id: string) => id.replaceAll("-", " ");
