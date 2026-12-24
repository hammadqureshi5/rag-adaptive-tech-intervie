import { request } from "./client";

export interface JobWelcome {
  title: string;
  open: boolean;
  max_questions: number;
  question_time_limit_s: number;
  session_time_limit_s: number;
  max_upload_mb: number;
  stores_raw_cv: boolean;
  llm_is_external: boolean;
}

export interface Question {
  id: string;
  number: number;
  total: number;
  text: string;
  skill?: string;
  time_limit_s: number;
  remaining_s: number;
  draft: string;
}

export interface InterviewState {
  status: "processing" | "review" | "ready" | "interviewing" | "reporting" | "completed" | "failed";
  step: string;
  error: string | null;
  job_title: string;
  apply_link: string;
  /** null while interviewing means the next question is still being prepared. */
  question: Question | null;
  redacted_cv?: string;
  redactions?: Record<string, number>;
  max_questions?: number;
  survey?: "open" | "done" | "off";
  feedback?: { summary: string; items: { skill: string; feedback: string }[] };
  fit_score?: number | null;
}

export type SurveyKey = "job_relevance" | "cv_relevance" | "clarity" | "difficulty" | "fairness";

const at = (token: string, rest = "") => `/interview/${encodeURIComponent(token)}${rest}`;

export const candidateApi = {
  welcome: (link: string) => request<JobWelcome>(`/apply/${encodeURIComponent(link)}`),
  apply(link: string, file: File, storeCv: boolean) {
    const body = new FormData();
    body.set("cv", file);
    body.set("consent", "true");
    body.set("consent_store_cv", String(storeCv));
    return request<{ token: string }>(`/apply/${encodeURIComponent(link)}`, { method: "POST", body });
  },
  state: (token: string) => request<InterviewState>(at(token)),
  confirm: (token: string, hide: string[]) => request(at(token, "/confirm"), { method: "POST", json: { hide } }),
  start: (token: string) => request(at(token, "/start"), { method: "POST" }),
  end: (token: string) => request(at(token, "/end"), { method: "POST" }),
  saveDraft: (token: string, question_id: string, text: string) =>
    // keepalive lets the last save finish while the page is closing.
    request<void>(at(token, "/draft"), { method: "PUT", json: { question_id, text }, keepalive: text.length < 15000 }),
  answer: (token: string, question_id: string, text: string) =>
    request<{ accepted: boolean; score?: number }>(at(token, "/answer"), { method: "POST", json: { question_id, text } }),
  survey: (token: string, ratings: Partial<Record<SurveyKey, number>>, comment: string) =>
    request(at(token, "/survey"), { method: "POST", json: { ratings, comment } }),
};
