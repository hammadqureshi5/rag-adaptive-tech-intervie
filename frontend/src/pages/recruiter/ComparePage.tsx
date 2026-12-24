import { useQueries } from "@tanstack/react-query";
import { Users } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { recruiterApi, type InterviewDetail } from "@/api/recruiter";
import { FitBar, SkillRadar } from "@/charts/charts";
import { StatusMessage } from "@/components/StatusMessage";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/primitives";
import { candidateName, compareRows, ESTIMATE_NOTE, percent } from "@/lib/report";
import { formatClock } from "@/lib/utils";
import { Section, Uncalibrated } from "./InterviewDetailPage";
import { MAX_COMPARE } from "./JobPage";
import { LoadError, PageTitle } from "./RecruiterApp";

const COLOURS = ["bg-chart-1", "bg-chart-2", "bg-chart-3"];

export function ComparePage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const ids = [...new Set((params.get("ids") ?? "").split(",").filter(Boolean))].slice(0, MAX_COMPARE);
  const results = useQueries({ queries: ids.map((i) => ({ queryKey: ["interview-detail", i], queryFn: () => recruiterApi.interview(i) })) });
  const failed = results.find((r) => r.error);
  const back = { to: `/recruiter/jobs/${id}`, label: "Back to job" };
  if (failed) return <LoadError error={failed.error} what="interview" onRetry={() => results.forEach((r) => r.refetch())} />;
  if (results.some((r) => !r.data)) return <div aria-busy="true" aria-label="Loading"><Skeleton className="h-9 w-72" /><Skeleton className="mt-6 h-96" /></div>;
  const details = results.map((r) => r.data!).filter((d) => d.report);
  if (details.length < 2)
    return (
      <StatusMessage icon={Users} title="Choose two or three candidates" action={<Button asChild><Link to={back.to}>Back to job</Link></Button>}>
        Tick completed interviews in the candidates table, then select Compare.
      </StatusMessage>
    );
  return (
    <>
      <PageTitle back={back} title="Compare candidates" />
      <Comparison details={details} />
    </>
  );
}

export function Comparison({ details }: { details: InterviewDetail[] }) {
  const rows = compareRows(details);
  const names = details.map((d) => candidateName(d.id));
  const reports = details.map((d) => d.report!);
  const facts: [string, (i: number) => ReactNode][] = [
    ["Job fit", (i) => <FitBar value={reports[i]!.fit_score} />],
    ["Job skills covered", (i) => `${percent(reports[i]!.jd_weight_coverage)}%`],
    ["Questions answered", (i) => details[i]!.answered],
    ["Answering time", (i) => formatClock(details[i]!.active_s ?? 0)],
  ];
  return (
    <div className="space-y-6">
      {reports.some((r) => !r.calibrated) && <Uncalibrated />}
      <Section title="Skills against the job" note={`${ESTIMATE_NOTE[reports[0]!.fit_estimate]} Candidates get different questions, so treat small gaps as no difference.`}>
        <SkillRadar rows={rows} names={names} required={reports[0]!.required_level}
                    summary={`Skill estimates for ${names.join(", ")}. The table below lists every value.`} />
      </Section>
      <Section title="Side by side">
        <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Side by side">
          <table className="w-full min-w-xl text-left">
            <thead className="border-b">
              <tr>
                <td />
                {details.map((d, i) => (
                  <th key={d.id} scope="col" className="py-2 pr-4 font-medium">
                    <span aria-hidden className={`mr-2 inline-block size-3 rounded-sm ${COLOURS[i]}`} />
                    <Link to={`/recruiter/interviews/${d.id}`} className="underline underline-offset-4">{names[i]}</Link>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y tabular-nums">
              {facts.map(([label, show]) => (
                <tr key={label}><th scope="row" className="py-2.5 pr-4 font-medium">{label}</th>{details.map((d, i) => <td key={d.id} className="pr-4">{show(i)}</td>)}</tr>
              ))}
              {rows.map((r) => (
                <tr key={r.key}>
                  <th scope="row" className="py-2.5 pr-4 font-normal">{r.display}</th>
                  {r.values.map((v, i) => <td key={i} className="pr-4">{v === null ? <span className="text-muted-foreground">Not assessed</span> : percent(v)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  );
}
