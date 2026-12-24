import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, Download, Info, Trash2, X } from "lucide-react";
import { Tooltip } from "radix-ui";
import { useState, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { recruiterApi, type Answer, type ExportKind, type InterviewDetail, type KeyPointResult, type PlannedSkill, type SkillReport } from "@/api/recruiter";
import { ClaimedVsShown, FitGauge, PathChart, SkillRadar } from "@/charts/charts";
import { Badge, SourceBadge, StatusBadge, VerdictBadge } from "@/components/badges";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Card, Skeleton } from "@/components/ui/primitives";
import { assessedSkills, candidateName, capitalise, compareRows, ESTIMATE_NOTE, estimateOf, percent, skillPath } from "@/lib/report";
import { cn, errorMessage, formatClock } from "@/lib/utils";
import { LoadError, PageTitle } from "./RecruiterApp";

const STOP_REASONS: Record<string, string> = {
  budget_used: "All planned questions were asked.",
  estimates_stable: "Ended early because the estimates had settled.",
  time_limit: "Ended because the time limit was reached.",
  ended_by_candidate: "The candidate ended the interview early.",
};

export function Uncalibrated() {
  return (
    <p className="flex gap-2 rounded-lg bg-warning px-4 py-3 text-warning-foreground">
      <Info className="mt-1 size-4 shrink-0" aria-hidden />
      <span><strong className="font-semibold">Scores are not calibrated yet.</strong> They show raw text similarity and have not been matched to how human experts score. Do not base decisions on them.</span>
    </p>
  );
}

export function Section({ title, note, children, className }: { title: string; note?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Card className={className}>
      <h2 className="text-lg font-semibold">{title}</h2>
      {note && <p className="max-w-prose text-sm text-muted-foreground">{note}</p>}
      <div className="mt-4">{children}</div>
    </Card>
  );
}

export function InterviewDetailPage() {
  const { id = "" } = useParams();
  const { data: detail, error, refetch } = useQuery({
    queryKey: ["interview-detail", id],
    queryFn: () => recruiterApi.interview(id),
    refetchInterval: (q) => (q.state.data && !["completed", "failed"].includes(q.state.data.status) ? 5000 : false),
  });
  if (error) return <LoadError error={error} what="interview" onRetry={refetch} />;
  if (!detail)
    return <div aria-busy="true" aria-label="Loading"><Skeleton className="h-9 w-72" /><Skeleton className="mt-6 h-48" /><Skeleton className="mt-6 h-96" /></div>;
  return <InterviewDashboard detail={detail} />;
}

export function InterviewDashboard({ detail }: { detail: InterviewDetail }) {
  const { report, plan } = detail;
  const assessed = assessedSkills(report?.skills ?? []);
  const tau = detail.settings?.adaptive ?? { tau_high: 0.7, tau_low: 0.35 };
  const name = candidateName(detail.id);
  // The estimate that is not the headline.
  const otherFit = (report?.fit_estimate === "evidence_only" ? report.fit_score_p_t : report?.fit_score_evidence_only) ?? null;
  return (
    <Tooltip.Provider delayDuration={150}>
      <PageTitle back={{ to: `/recruiter/jobs/${detail.job_id}`, label: detail.job_title }} title={name}>
        <Actions detail={detail} />
      </PageTitle>
      <div className="space-y-6">
        {report && !report.calibrated && <Uncalibrated />}
        <Card className="flex flex-wrap items-center gap-x-10 gap-y-6">
          {report && (
            <div>
              <h2 className="mb-1 font-medium">Job fit</h2>
              <FitGauge value={report.fit_score} />
            </div>
          )}
          <dl className="grid flex-1 basis-72 grid-cols-2 gap-x-8 gap-y-4 lg:grid-cols-3">
            <Fact label="Status"><StatusBadge status={detail.status} /></Fact>
            <Fact label="Level">{capitalise(detail.seniority)}</Fact>
            <Fact label="Questions answered">{detail.answered}{plan && ` of ${plan.total_budget}`}</Fact>
            <Fact label="Answering time">{formatClock(detail.active_s ?? 0)}</Fact>
            {report && <Fact label="Job skills covered" help="Share of the job's weighted skills that got at least one question. Fit is based only on these.">{percent(report.jd_weight_coverage)}%</Fact>}
            {report && (
              <Fact label={report.fit_estimate === "evidence_only" ? "Fit including CV claims" : "Fit from answers only"}
                    help="The CV sets where each skill starts. The final estimate (P) keeps some of that. Answers only removes it, but does not allow for candidates who claimed more and so got harder questions.">
                {otherFit === null ? "–" : Math.round(otherFit)}
              </Fact>
            )}
          </dl>
          {(detail.error || report) && <p className="w-full text-sm text-muted-foreground">{detail.error ?? STOP_REASONS[report!.stop_reason] ?? report!.stop_reason}</p>}
        </Card>

        {report && (
          <>
            <div className="grid gap-6 lg:grid-cols-2">
              <Section title="Skills against the job" note={ESTIMATE_NOTE[report.fit_estimate]}>
                <SkillRadar rows={compareRows([detail])} names={[name]} required={report.required_level}
                            summary={`Estimated skill against a needed level of ${percent(report.required_level)}. ${assessed.map((s) => `${s.display} ${percent(estimateOf(report, s))}`).join(", ")}`} />
              </Section>
              <Section title="Claimed and shown level" note="A skill needs at least two answers before a level is shown.">
                <ClaimedVsShown skills={assessed} />
              </Section>
            </div>
            <Section title="How the interview adapted" note="The estimate (P) after each answer. Reaching a line changes the difficulty tier of the next question.">
              <div className="grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-3">
                {assessed.map((s) => <PathChart key={s.key} name={s.display} points={skillPath(detail, s.key)} high={tau.tau_high} low={tau.tau_low} />)}
              </div>
            </Section>
            <Section title="All skill numbers"><SkillTable skills={report.skills} /></Section>
          </>
        )}
        {plan && <SkillMatch skills={plan.skills} />}
        {report && (
          <Section title="Feedback" note={report.feedback_source === "llm" ? "Written by the AI model from the missed key points. It does not affect any score." : "Assembled from the missed key points."}>
            <p className="max-w-prose">{report.feedback.summary}</p>
            {report.feedback.items.map((item) => (
              <div key={item.skill} className="mt-4 max-w-prose"><h3 className="font-medium">{item.skill}</h3><p>{item.feedback}</p></div>
            ))}
          </Section>
        )}
        {detail.transcript.length > 0 && <Transcript detail={detail} />}
        {detail.transcript.length === 0 && !report && <Card className="text-muted-foreground">There are no answers yet. This page updates by itself.</Card>}
      </div>
    </Tooltip.Provider>
  );
}

function Fact({ label, help, children }: { label: string; help?: string; children: ReactNode }) {
  return (
    <div>
      <dt className="flex items-center gap-1 text-sm text-muted-foreground">{label}{help && <Help text={help} label={label} />}</dt>
      <dd className="mt-0.5 font-medium">{children}</dd>
    </div>
  );
}

/** Opens on hover and focus, and also on click, tap or Enter (touch screens have no hover). */
function Hint({ text, children }: { text: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <Tooltip.Root open={open} onOpenChange={setOpen}>
      <Tooltip.Trigger
        asChild
        onClick={(e) => {
          e.preventDefault(); // stops Radix from closing it
          setOpen(true);
        }}
      >
        {children}
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content sideOffset={6} collisionPadding={12} className="z-50 max-w-xs rounded-md border bg-card px-3 py-2 text-sm shadow-md">{text}</Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

const Help = ({ text, label }: { text: string; label: string }) => (
  <Hint text={text}>
    <button type="button" aria-label={`About ${label}`} className="rounded-full p-1"><Info className="size-3.5" aria-hidden /></button>
  </Hint>
);

function Actions({ detail }: { detail: InterviewDetail }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const download = useMutation({ mutationFn: (kind: ExportKind) => recruiterApi.download(detail.id, kind), onError: (e) => toast.error(errorMessage(e)) });
  const replay = useMutation({
    mutationFn: () => recruiterApi.replay(detail.id),
    onSuccess: (r) =>
      r.matches ? toast.success(`Replay matched all ${r.events_original} logged steps.`)
        : toast.error("The replay did not match the log.", { description: r.differences[0] }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const erase = useMutation({
    mutationFn: () => recruiterApi.deleteInterview(detail.id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["interviews", detail.job_id] });
      toast.success("Candidate deleted");
      navigate(`/recruiter/jobs/${detail.job_id}`, { replace: true });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const exports: [ExportKind, string][] = [["pdf", "PDF report"], ["skills", "Skills CSV"], ["answers", "Answers CSV"]];
  return (
    <div className="flex flex-wrap gap-2">
      {detail.report && exports.map(([kind, label]) => (
        <Button key={kind} variant="outline" size="sm" busy={download.isPending && download.variables === kind} onClick={() => download.mutate(kind)}>
          <Download aria-hidden /> {label}
        </Button>
      ))}
      {detail.report && <Button variant="ghost" size="sm" busy={replay.isPending} onClick={() => replay.mutate()}>Check replay</Button>}
      <Button variant="ghost" size="sm" onClick={() => setAsking(true)}><Trash2 aria-hidden /> Delete</Button>
      <ConfirmDialog open={asking} onOpenChange={setAsking} title={`Delete ${candidateName(detail.id)}?`}
        actions={<><Button variant="outline" onClick={() => setAsking(false)}>Cancel</Button>
          <Button variant="destructive" busy={erase.isPending} onClick={() => erase.mutate()}>Delete candidate</Button></>}>
        This permanently erases their CV text, answers, results, survey and log. It cannot be undone.
      </ConfirmDialog>
    </div>
  );
}

function SkillTable({ skills }: { skills: SkillReport[] }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="All skill numbers">
      <table className="w-full min-w-3xl text-left">
        <thead className="border-b text-sm">
          <tr>{["Skill", "Need", "Questions", "Mean score", "Estimate", "P start", "P final", "Tier", "Claimed", "Shown", "Verdict"].map((h) => <th key={h} className="py-2 pr-4 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y tabular-nums">
          {skills.map((s) => (
            <tr key={s.key} className={cn(s.questions === 0 && "text-muted-foreground")}>
              <th scope="row" className="py-2.5 pr-4 font-medium">{s.display}</th>
              <td className="pr-4">{s.requirement === "none" ? "CV only" : capitalise(s.requirement)}</td>
              <td className="pr-4">{s.questions}</td>
              <td className="pr-4">{percent(s.mean_score)}</td>
              <td className="pr-4">{percent(s.evidence_estimate)}</td>
              <td className="pr-4">{percent(s.p0)}</td>
              <td className="pr-4">{s.questions ? percent(s.p_final) : "–"}</td>
              <td className="pr-4">{s.questions ? s.final_tier : "–"}</td>
              <td className="pr-4">{s.claimed_level ? capitalise(s.claimed_level) : "–"}</td>
              <td className="pr-4">{s.demonstrated_level ? capitalise(s.demonstrated_level) : "–"}</td>
              <td>{s.questions ? <VerdictBadge verdict={s.verdict} /> : "Not asked"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SkillMatch({ skills }: { skills: PlannedSkill[] }) {
  const groups: [PlannedSkill["status"], string, string][] = [
    ["matched", "In the job and the CV", "None"],
    ["missing", "In the job, not in the CV", "None: the CV mentions every skill"],
    ["cv_only", "Only in the CV", "None"],
  ];
  return (
    <Section title="Skill match" note="Compares the job with the CV, before any question was asked.">
      <div className="grid gap-6 md:grid-cols-3">
        {groups.map(([status, label, none]) => {
          const list = skills.filter((s) => s.status === status);
          return (
            <section key={status}>
              <h3 className="text-sm font-medium">{label}</h3>
              <ul className="mt-2 flex flex-wrap gap-2">
                {list.map((s) => (
                  <li key={s.key} title={s.cv_evidence || undefined}>
                    <Badge tone={status === "matched" ? "accent" : status === "missing" ? "warning" : "neutral"}>
                      {s.display}{s.requirement === "preferred" && <span className="font-normal">(preferred)</span>}
                    </Badge>
                  </li>
                ))}
                {list.length === 0 && <li className="text-muted-foreground">{none}</li>}
              </ul>
            </section>
          );
        })}
      </div>
    </Section>
  );
}

function Transcript({ detail }: { detail: InterviewDetail }) {
  const names = Object.fromEntries((detail.plan?.skills ?? []).map((s) => [s.key, s.display]));
  return (
    <Section title="Transcript" note="A key point counts as covered when a sentence in the answer is close enough in meaning. Hover over or focus its number to see that sentence.">
      <ol className="divide-y">{detail.transcript.map((a) => <TranscriptItem key={a.question.id} answer={a} skill={names[a.question.skill] ?? a.question.skill} />)}</ol>
    </Section>
  );
}

function TranscriptItem({ answer: a, skill }: { answer: Answer; skill: string }) {
  const covered = a.result.key_points.filter((k) => k.covered).length;
  return (
    <li className="py-6 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">Question {a.number}</span>
        <Badge>{skill}</Badge>
        <Badge>Tier {a.question.tier}</Badge>
        <SourceBadge source={a.question.source} mode={a.question.provenance.mode} />
        {a.late && <Badge tone="warning">Late</Badge>}
        <span className="ml-auto font-medium tabular-nums">Score {percent(a.result.score)}</span>
      </div>
      <h3 className="mt-3 max-w-prose font-semibold"><RichText text={a.question.text} /></h3>
      <div className="mt-3 max-w-prose break-words">
        {a.answer.trim() ? <RichText text={a.answer} /> : <p className="text-muted-foreground">No answer was given.</p>}
      </div>
      <p className="mt-4 text-sm font-medium">Key points: {covered} of {a.result.key_points.length} covered</p>
      <ul className="mt-2 space-y-1.5">{a.result.key_points.map((k, i) => <KeyPoint key={i} point={k} />)}</ul>
      {a.question.passages.length > 0 && (
        <details className="group mt-4">
          <summary className="flex w-fit cursor-pointer list-none items-center gap-1 text-sm font-medium">
            <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden /> Retrieved passages ({a.question.passages.length})
          </summary>
          <ul className="mt-3 space-y-3">
            {a.question.passages.map((p) => (
              <li key={p.id} className="max-w-prose rounded-lg bg-muted p-4 text-sm">
                <p className="font-medium">{p.title}</p>
                <p className="mt-1">{p.text}</p>
                <p className="mt-2 font-mono text-xs text-muted-foreground">{p.source}</p>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}

function KeyPoint({ point: k }: { point: KeyPointResult }) {
  const Icon = k.covered ? Check : X;
  return (
    <li className="flex max-w-prose items-start gap-2">
      <Icon className={cn("mt-1 size-4 shrink-0", k.covered ? "text-success" : "text-destructive")} strokeWidth={3} aria-hidden />
      <span className={cn("rounded px-1.5", k.covered ? "bg-success/10" : "bg-destructive/10")}>
        <span className="sr-only">{k.covered ? "Covered: " : "Missed: "}</span>{k.text}
      </span>
      <Hint text={<><p className="font-medium">Similarity {k.similarity.toFixed(2)}</p>{k.best_unit && <p className="mt-1">Closest part of the answer: “{k.best_unit.slice(0, 240)}”</p>}</>}>
        <button type="button" className="ml-auto shrink-0 rounded px-1 text-sm text-muted-foreground tabular-nums underline decoration-dotted underline-offset-4" aria-label={`Similarity ${k.similarity.toFixed(2)}`}>
          {k.similarity.toFixed(2)}
        </button>
      </Hint>
    </li>
  );
}
