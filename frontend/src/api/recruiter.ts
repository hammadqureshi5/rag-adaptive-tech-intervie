import { useSyncExternalStore } from "react";
import { ApiError, request, send } from "./client";

export type Seniority = "intern" | "junior" | "mid" | "senior" | "lead";
export type Level = "beginner" | "intermediate" | "advanced";
export type Verdict = "confirmed" | "overstated" | "understated" | "not_claimed" | "insufficient_evidence";
export type InterviewStatus = "processing" | "review" | "ready" | "interviewing" | "reporting" | "completed" | "failed";

export interface JobSkill {
  name: string;
  context: string;
}
export interface JobProfile {
  title: string;
  seniority: Seniority;
  required_skills: JobSkill[];
  preferred_skills: JobSkill[];
}
export interface Job {
  id: string;
  link_token: string;
  title: string;
  description: string;
  status: "processing" | "ready" | "failed";
  error: string | null;
  profile: JobProfile | null;
  created_at: string;
  candidates: number;
}
export interface InterviewSummary {
  id: string;
  job_id: string;
  status: InterviewStatus;
  step: string;
  error: string | null;
  fit_score: number | null;
  answered: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}
export interface PlannedSkill {
  key: string;
  display: string;
  known: boolean;
  status: "matched" | "missing" | "cv_only";
  requirement: "required" | "preferred" | "none";
  weight: number;
  claimed_level: Level | null;
  cv_evidence: string;
  budget: number;
  start_tier: number;
  p0: number;
}
export interface KeyPointResult {
  text: string;
  similarity: number;
  covered: boolean;
  best_unit: string;
}
export interface Answer {
  number: number;
  question: {
    id: string;
    text: string;
    skill: string;
    tier: number;
    source: "bank" | "generated" | "bank_fallback";
    passages: { id: string; title: string; text: string; source: string }[];
    provenance: { mode?: string };
  };
  answer: string;
  result: { raw: number; score: number; calibrated: boolean; key_points: KeyPointResult[] };
  p_before: number;
  p_after: number;
  tier_before: number;
  tier_after: number;
  elapsed_s: number;
  late: boolean;
}
export interface SkillReport {
  key: string;
  display: string;
  status: PlannedSkill["status"];
  requirement: PlannedSkill["requirement"];
  weight: number;
  p0: number;
  p_final: number;
  evidence_estimate: number | null;
  final_tier: number;
  questions: number;
  mean_score: number | null;
  claimed_level: Level | null;
  demonstrated_level: Level | null;
  verdict: Verdict;
}
export interface Report {
  seniority: Seniority;
  required_level: number;
  fit_score: number | null;
  fit_estimate: "evidence_only" | "p_t";
  fit_score_evidence_only: number | null;
  fit_score_p_t: number | null;
  jd_weight_coverage: number;
  calibrated: boolean;
  stop_reason: string;
  skills: SkillReport[];
  feedback: { summary: string; items: { skill: string; feedback: string; source_passage_ids: string[] }[] };
  feedback_source: "llm" | "template";
}
export interface InterviewDetail extends InterviewSummary {
  job_title: string;
  seniority: Seniority;
  redactions: Record<string, number> | null;
  plan: { seniority: Seniority; total_budget: number; skills: PlannedSkill[] } | null;
  active_s: number | null;
  transcript: Answer[];
  report: Report | null;
  settings: { adaptive: { tau_high: number; tau_low: number }; scoring: { covered_threshold: number } } | null;
}
export interface ReplayResult {
  matches: boolean;
  events_original: number;
  max_numeric_difference: number;
  differences: string[];
}

// ---- Sign-in token: this tab only, gone when it closes ----
const KEY = "admin-token";
let token: string | null = null;
try {
  token = sessionStorage.getItem(KEY);
} catch {
  // Storage can be blocked; signing in then lasts until the page reloads.
}
const listeners = new Set<() => void>();

export function setToken(value: string | null) {
  token = value;
  try {
    if (value) sessionStorage.setItem(KEY, value);
    else sessionStorage.removeItem(KEY);
  } catch {
    // See above.
  }
  listeners.forEach((notify) => notify());
}

export const useSignedIn = () =>
  useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => token !== null,
  );

async function guarded<T>(call: (headers: Record<string, string>) => Promise<T>): Promise<T> {
  try {
    return await call({ Authorization: `Bearer ${token}` });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) setToken(null);
    throw error;
  }
}
export const call = <T>(path: string, init: RequestInit & { json?: unknown } = {}) =>
  guarded((headers) => request<T>(path, { ...init, headers }));

/** Downloads need the sign-in header, so a plain link would not work. */
export async function saveFile(path: string, name: string) {
  const response = await guarded((headers) => send(path, { headers }));
  const url = URL.createObjectURL(await response.blob());
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

export type ExportKind = "pdf" | "skills" | "answers";

export const recruiterApi = {
  async login(password: string) {
    const reply = await request<{ token: string }>("/auth/login", { method: "POST", json: { password } });
    setToken(reply.token);
  },
  jobs: () => call<Job[]>("/jobs"),
  job: (id: string) => call<Job>(`/jobs/${id}`),
  createJob: (title: string, description: string) => call<Job>("/jobs", { method: "POST", json: { title, description } }),
  updateJob: (id: string, changes: Partial<Omit<JobProfile, "title">>) => call<Job>(`/jobs/${id}`, { method: "PATCH", json: changes }),
  retryJob: (id: string) => call<Job>(`/jobs/${id}/extract`, { method: "POST" }),
  parseJobFile(file: File) {
    const body = new FormData();
    body.set("file", file);
    return call<{ text: string }>("/jobs/parse-file", { method: "POST", body });
  },
  interviews: (jobId: string) => call<InterviewSummary[]>(`/jobs/${jobId}/interviews`),
  interview: (id: string) => call<InterviewDetail>(`/interviews/${id}`),
  deleteInterview: (id: string) => call<void>(`/interviews/${id}`, { method: "DELETE" }),
  replay: (id: string) => call<ReplayResult>(`/interviews/${id}/replay`, { method: "POST" }),
  taxonomy: () => call<Record<string, { display: string }>>("/admin/taxonomy"),
  download: (id: string, kind: ExportKind) =>
    saveFile(`/interviews/${id}/export?kind=${kind}`, kind === "pdf" ? `${id}.pdf` : `${id}-${kind}.csv`),
};
