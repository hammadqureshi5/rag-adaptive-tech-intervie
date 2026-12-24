import { call, saveFile } from "./recruiter";

export const BLOOMS = ["remember", "understand", "apply", "analyze", "evaluate", "create"] as const;
export interface BankQuestion {
  id: string;
  question: string;
  skill: string;
  domain: string;
  tier: number;
  bloom_level: (typeof BLOOMS)[number];
  reference_answers: string[];
  key_points: { text: string; weight: number }[];
  source: string;
}
export interface GeneratedItem {
  id: string;
  skill: string;
  tier: number;
  status: string;
  created_at: string;
  payload: {
    text: string;
    bloom_level: BankQuestion["bloom_level"];
    reference_answers: string[];
    key_points: { text: string; weight: number; source_passage_ids: string[] }[];
    passages: { id: string; title: string; text: string }[];
    provenance: { model?: string; mode?: string };
  };
}
export interface ImportResult {
  valid: number;
  imported: number;
  errors: string[];
}
export interface Passage {
  id: string;
  text: string;
  skill: string;
  source: string;
  title: string;
  tier: number | null;
}
export interface TaxonomyEntry {
  display: string;
  aliases: string[];
  domain: string;
}
export type SettingsValues = Record<string, Record<string, unknown>>;
export interface SettingsReply {
  values: SettingsValues;
  calibrated: boolean;
}
export interface ModelCheck {
  ok: boolean;
  provider: string;
  message?: string;
  model?: string;
  latency_s?: number;
  skills?: string[];
}

const form = (fields: Record<string, string | Blob>) => {
  const body = new FormData();
  Object.entries(fields).forEach(([k, v]) => body.set(k, v));
  return body;
};
const seg = encodeURIComponent;

export const adminApi = {
  questions: () => call<BankQuestion[]>("/admin/questions"),
  addQuestion: (q: BankQuestion) => call<BankQuestion>("/admin/questions", { method: "POST", json: q }),
  editQuestion: (q: BankQuestion) => call<BankQuestion>(`/admin/questions/${seg(q.id)}`, { method: "PUT", json: q }),
  deleteQuestion: (id: string) => call<void>(`/admin/questions/${seg(id)}`, { method: "DELETE" }),
  importQuestions: (file: File, dryRun: boolean) =>
    call<ImportResult>(`/admin/questions/import?dry_run=${dryRun}`, { method: "POST", body: form({ file }) }),
  generated: () => call<GeneratedItem[]>("/admin/generated"),
  approve: (id: string, question: BankQuestion | null) => call<BankQuestion>(`/admin/generated/${seg(id)}/approve`, { method: "POST", json: { question } }),
  reject: (id: string) => call<void>(`/admin/generated/${seg(id)}/reject`, { method: "POST" }),
  passages: () => call<Passage[]>("/admin/passages"),
  uploadPassage: (file: File, skill: string, title: string, tier: string) =>
    call<{ file: string }>("/admin/passages", { method: "POST", body: form({ file, skill, title, ...(tier && { tier }) }) }),
  deletePassage: (name: string) => call<void>(`/admin/passages/${seg(name)}`, { method: "DELETE" }),
  reindex: () => call<ReindexStatus>("/admin/reindex", { method: "POST" }),
  reindexStatus: () => call<ReindexStatus>("/admin/reindex"),
  taxonomy: () => call<Record<string, TaxonomyEntry>>("/admin/taxonomy"),
  saveSkill: (key: string, entry: TaxonomyEntry) => call<TaxonomyEntry>(`/admin/taxonomy/${seg(key)}`, { method: "PUT", json: entry }),
  deleteSkill: (key: string) => call<void>(`/admin/taxonomy/${seg(key)}`, { method: "DELETE" }),
  settings: () => call<SettingsReply>("/admin/settings"),
  saveSettings: (changes: SettingsValues) => call<SettingsReply>("/admin/settings", { method: "PATCH", json: changes }),
  testModel: () => call<ModelCheck>("/admin/test-model", { method: "POST" }),
};
export interface ReindexStatus {
  state: "idle" | "running" | "done" | "failed";
  error: string | null;
  passages?: number;
}

// ---- Research ----
export interface ScriptInfo {
  key: string;
  title: string;
  description: string;
  file: string | null;
  file_optional: boolean;
  has_file: boolean;
  has_sample: boolean;
}
export interface Run {
  id: string;
  script: string;
  status: "running" | "completed" | "failed" | "cancelled";
  error: string | null;
  started_at: string;
  finished_at: string | null;
  options: Record<string, unknown>;
}
export type Cell = string | number | null;
export interface RunDetail extends Run {
  log: string;
  files: string[];
  has_calibration: boolean;
  summary: null | {
    synthetic: boolean;
    seed: number;
    notes: string[];
    tables: { name: string; title: string; columns: string[]; rows: Cell[][]; note: string }[];
    plots: { title: string; note: string; rows: { label: string; value: number | null; low: number | null; high: number | null }[] }[];
  };
}
export interface RatingSet {
  id: string;
  created_at: string;
  items: number;
  raters: Record<string, number>;
}
export interface Rating {
  correctness: number;
  relevance: number;
  clarity: number;
  difficulty: number;
  factual_error: boolean;
  comment: string;
}
export interface RatingItem {
  item_id: string;
  job_title: string;
  skill: string;
  job_context: string;
  cv_evidence: string;
  question: string;
  reference_answer: string;
  key_points: string[];
  rating: Rating | null;
}

export const researchApi = {
  scripts: () => call<ScriptInfo[]>("/research/scripts"),
  uploadData: (name: string, file: File) => call<{ rows: number }>(`/research/data/${seg(name)}`, { method: "POST", body: form({ file }) }),
  runs: () => call<Run[]>("/research/runs"),
  run: (id: string) => call<RunDetail>(`/research/runs/${seg(id)}`),
  start: (body: Record<string, unknown>) => call<Run>("/research/runs", { method: "POST", json: body }),
  cancel: (id: string) => call<unknown>(`/research/runs/${seg(id)}/cancel`, { method: "POST" }),
  download: (id: string, name: string) => saveFile(`/research/runs/${seg(id)}/files/${seg(name)}`, `${id}-${name}`),
  useCalibration: (id: string) => call<unknown>(`/research/runs/${seg(id)}/use-calibration`, { method: "POST" }),
  removeCalibration: () => call<void>("/research/calibration", { method: "DELETE" }),
  ratingSets: () => call<RatingSet[]>("/research/rating-sets"),
  ratingItems: (id: string, rater: string) => call<RatingItem[]>(`/research/rating-sets/${seg(id)}/items?rater=${seg(rater)}`),
  saveRating: (id: string, item: string, rater: string, rating: Rating) =>
    call<void>(`/research/rating-sets/${seg(id)}/items/${seg(item)}`, { method: "PUT", json: { rater, ...rating } }),
  downloadRatings: (id: string) => saveFile(`/research/rating-sets/${seg(id)}/ratings.csv`, `${id}-ratings.csv`),
  importRatings: (id: string, file: File) => call<{ imported: number; errors: string[] }>(`/research/rating-sets/${seg(id)}/import`, { method: "POST", body: form({ file }) }),
};
