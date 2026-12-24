/** Turns API data into chart rows. Everything shown is a stored number; nothing is rescored here. */
import type { InterviewDetail, Level, Report, SkillReport } from "@/api/recruiter";

export const LEVELS: Level[] = ["beginner", "intermediate", "advanced"];
export const levelNumber = (level: Level | null) => (level ? LEVELS.indexOf(level) + 1 : null);
export const candidateName = (id: string) => `Candidate ${id.slice(0, 6).toUpperCase()}`;
export const capitalise = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
export const percent = (value: number | null | undefined) => (value == null ? "–" : `${Math.round(value * 100)}`);

export const formatDate = (iso: string) =>
  // The API stores UTC without an offset.
  new Date(/[Z+]/.test(iso) ? iso : `${iso}Z`).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** Skills the job asked for that got at least one answer. */
export const assessedSkills = (skills: SkillReport[]) => skills.filter((s) => s.weight > 0 && s.questions > 0);

/** The same estimate the headline fit score uses, so charts and headline never disagree. */
export const estimateOf = (report: Report, skill: SkillReport) =>
  report.fit_estimate === "p_t" ? skill.p_final : skill.evidence_estimate;

export const ESTIMATE_NOTE: Record<Report["fit_estimate"], string> = {
  evidence_only: "Estimated from the answers only, from 0 to 100.",
  p_t: "The final estimate (P) for each skill, from 0 to 100. It starts from the CV and moves with each answer.",
};

export interface PathPoint {
  /** 0 is the starting estimate, then 1, 2, ... for this skill's answers. */
  step: number;
  question: number | null;
  p: number;
  tier: number;
  score: number | null;
}

/** The adaptive path of one skill: P and tier at the start and after each answer. */
export function skillPath(detail: InterviewDetail, key: string): PathPoint[] {
  const plan = detail.plan?.skills.find((s) => s.key === key);
  if (!plan) return [];
  const answers = detail.transcript.filter((a) => a.question.skill === key);
  return [
    { step: 0, question: null, p: plan.p0, tier: plan.start_tier, score: null },
    ...answers.map((a, i) => ({ step: i + 1, question: a.number, p: a.p_after, tier: a.tier_after, score: a.result.score })),
  ];
}

export interface CompareRow {
  key: string;
  display: string;
  /** One value per candidate, in the order given; null means not assessed. */
  values: (number | null)[];
}

export function compareRows(details: InterviewDetail[]): CompareRow[] {
  const rows = new Map<string, CompareRow>();
  details.forEach((detail, i) =>
    assessedSkills(detail.report?.skills ?? []).forEach((s) => {
      const row = rows.get(s.key) ?? { key: s.key, display: s.display, values: details.map(() => null) };
      row.values[i] = estimateOf(detail.report!, s);
      rows.set(s.key, row);
    }),
  );
  return [...rows.values()];
}
