import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeftRight, ArrowUp, Copy, Loader2, Plus, Users, X } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { recruiterApi, type InterviewStatus, type InterviewSummary, type Job, type JobSkill, type Seniority } from "@/api/recruiter";
import { FitBar } from "@/charts/charts";
import { STATUS_LABELS, StatusBadge } from "@/components/badges";
import { Button } from "@/components/ui/button";
import { Card, Checkbox, Input, Skeleton } from "@/components/ui/primitives";
import { candidateName, capitalise, formatDate } from "@/lib/report";
import { cn, errorMessage } from "@/lib/utils";
import { LoadError, PageTitle } from "./RecruiterApp";

export const MAX_COMPARE = 3;
const SENIORITIES: Seniority[] = ["intern", "junior", "mid", "senior", "lead"];

export function JobPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const { data: job, error, refetch } = useQuery({
    queryKey: ["job", id],
    queryFn: () => recruiterApi.job(id),
    refetchInterval: (q) => (q.state.data?.status === "processing" ? 1000 : false),
  });
  const retry = useMutation({
    mutationFn: () => recruiterApi.retryJob(id),
    onSuccess: (updated) => queryClient.setQueryData(["job", id], updated),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const back = { to: "/recruiter", label: "Jobs" };
  if (error) return <LoadError error={error} what="job" onRetry={refetch} />;
  if (!job) return <div aria-busy="true" aria-label="Loading"><Skeleton className="h-9 w-72" /><Skeleton className="mt-6 h-48" /><Skeleton className="mt-6 h-64" /></div>;
  return (
    <>
      <PageTitle back={back} title={job.title} />
      {job.status === "processing" && (
        <Card role="status" className="flex items-center gap-3"><Loader2 className="size-5 animate-spin text-primary" aria-hidden /> Finding the skills this job asks for</Card>
      )}
      {job.status === "failed" && (
        <Card role="alert">
          <p>{job.error}</p>
          <p className="mt-1 text-muted-foreground">You can also add the skills yourself below.</p>
          <Button className="mt-4" onClick={() => retry.mutate()} busy={retry.isPending}>Try again</Button>
        </Card>
      )}
      {job.status !== "processing" && (
        <div className="space-y-6">
          {job.status === "ready" && <InterviewLink job={job} />}
          <SkillsEditor key={JSON.stringify(job.profile)} job={job} />
          <Candidates jobId={id} />
        </div>
      )}
    </>
  );
}

function InterviewLink({ job }: { job: Job }) {
  const url = `${window.location.origin}/apply/${job.link_token}`;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      toast.success("Link copied");
    } catch {
      toast.error("The link could not be copied. Select it and copy it yourself.");
    }
  };
  return (
    <Card>
      <h2 className="text-lg font-semibold"><label htmlFor="link">Interview link</label></h2>
      <p className="text-muted-foreground">Send this to candidates. Each person who opens it starts their own interview.</p>
      <div className="mt-3 flex gap-3">
        <Input id="link" readOnly value={url} onFocus={(e) => e.target.select()} className="font-mono text-sm" />
        <Button variant="outline" onClick={copy}><Copy aria-hidden /> Copy</Button>
      </div>
    </Card>
  );
}

type Group = "required_skills" | "preferred_skills";
const GROUPS: { key: Group; label: string; other: Group; move: string }[] = [
  { key: "required_skills", label: "Required", other: "preferred_skills", move: "preferred" },
  { key: "preferred_skills", label: "Preferred", other: "required_skills", move: "required" },
];

function SkillsEditor({ job }: { job: Job }) {
  const queryClient = useQueryClient();
  const saved = { seniority: job.profile?.seniority ?? "mid", required_skills: job.profile?.required_skills ?? [], preferred_skills: job.profile?.preferred_skills ?? [] };
  const [draft, setDraft] = useState<{ seniority: Seniority } & Record<Group, JobSkill[]>>(saved);
  const { data: taxonomy } = useQuery({ queryKey: ["taxonomy"], queryFn: recruiterApi.taxonomy, staleTime: Infinity });
  const save = useMutation({
    mutationFn: () => recruiterApi.updateJob(job.id, draft),
    onSuccess: (updated) => {
      queryClient.setQueryData<Job>(["job", job.id], (old) => ({ ...updated, candidates: old?.candidates ?? 0 }));
      toast.success("Changes saved");
    },
  });
  const changed = JSON.stringify(draft) !== JSON.stringify(saved);
  const empty = draft.required_skills.length + draft.preferred_skills.length === 0;
  const remove = (group: Group, name: string) => setDraft({ ...draft, [group]: draft[group].filter((s) => s.name !== name) });

  return (
    <Card>
      <h2 className="text-lg font-semibold">What this job needs</h2>
      <p className="max-w-prose text-muted-foreground">These were found automatically. Correct anything that is wrong. Changes apply to candidates who upload their CV afterwards.</p>
      <div className="mt-5">
        <label htmlFor="seniority" className="font-medium">Seniority</label>
        <select id="seniority" value={draft.seniority} onChange={(e) => setDraft({ ...draft, seniority: e.target.value as Seniority })}
                className="mt-2 block h-11 w-44 rounded-md border border-input bg-card px-3">
          {SENIORITIES.map((s) => <option key={s} value={s}>{capitalise(s)}</option>)}
        </select>
      </div>
      <datalist id="known-skills">{Object.values(taxonomy ?? {}).map((s) => <option key={s.display} value={s.display} />)}</datalist>
      <div className="mt-6 grid gap-6 md:grid-cols-2">
        {GROUPS.map(({ key, label, other, move }) => (
          <section key={key} aria-label={`${label} skills`}>
            <h3 className="font-medium">{label}</h3>
            <ul className="mt-2 flex min-h-10 flex-wrap gap-2">
              {draft[key].map((skill) => (
                <li key={skill.name} title={skill.context || undefined} className="flex items-center rounded-md bg-muted pl-3">
                  {skill.name}
                  <button type="button" aria-label={`Move ${skill.name} to ${move}`} title={`Move to ${move}`} className="ml-1 cursor-pointer rounded-md p-2.5 hover:bg-border"
                          onClick={() => setDraft({ ...draft, [key]: draft[key].filter((s) => s !== skill), [other]: [...draft[other], skill] })}>
                    <ArrowLeftRight className="size-3.5" aria-hidden />
                  </button>
                  <button type="button" aria-label={`Remove ${skill.name}`} title="Remove" className="cursor-pointer rounded-md p-2.5 hover:bg-border" onClick={() => remove(key, skill.name)}>
                    <X className="size-3.5" aria-hidden />
                  </button>
                </li>
              ))}
              {draft[key].length === 0 && <li className="py-2 text-muted-foreground">None</li>}
            </ul>
            <AddSkill label={label.toLowerCase()} taken={[...draft.required_skills, ...draft.preferred_skills].map((s) => s.name.toLowerCase())}
                      onAdd={(name) => setDraft({ ...draft, [key]: [...draft[key], { name, context: "" }] })} />
          </section>
        ))}
      </div>
      <p role="alert" className="mt-3 min-h-6 text-destructive">{empty ? "Add at least one skill." : save.error && errorMessage(save.error)}</p>
      <div className="mt-2 flex gap-3">
        <Button onClick={() => save.mutate()} busy={save.isPending} disabled={!changed || empty}>Save changes</Button>
        {changed && <Button variant="ghost" onClick={() => setDraft(saved)}>Undo</Button>}
      </div>
    </Card>
  );
}

function AddSkill({ label, taken, onAdd }: { label: string; taken: string[]; onAdd: (name: string) => void }) {
  const [name, setName] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const value = name.trim();
    if (!value) return;
    if (taken.includes(value.toLowerCase())) return void toast.error(`${value} is already listed.`);
    onAdd(value);
    setName("");
  };
  return (
    <form onSubmit={submit} className="mt-3 flex gap-2">
      <Input list="known-skills" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} aria-label={`Add a ${label} skill`} placeholder="Add a skill" />
      <Button type="submit" variant="outline"><Plus aria-hidden /> Add</Button>
    </form>
  );
}

type SortKey = "id" | "status" | "fit_score" | "answered" | "created_at";
const COLUMNS: { key: SortKey; label: string }[] = [
  { key: "id", label: "Candidate" },
  { key: "status", label: "Status" },
  { key: "fit_score", label: "Job fit" },
  { key: "answered", label: "Questions" },
  { key: "created_at", label: "Applied" },
];

function Candidates({ jobId }: { jobId: string }) {
  const navigate = useNavigate();
  const { data: rows, error, refetch } = useQuery({ queryKey: ["interviews", jobId], queryFn: () => recruiterApi.interviews(jobId), refetchInterval: 10000 });
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<InterviewStatus | "all">("all");
  const [sort, setSort] = useState<{ key: SortKey; down: boolean }>({ key: "created_at", down: true });
  const [picked, setPicked] = useState<string[]>([]);

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    const compare = (a: InterviewSummary, b: InterviewSummary) => {
      const [x, y] = [a[sort.key], b[sort.key]];
      if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1; // unknown always last
      return (x < y ? -1 : x > y ? 1 : 0) * (sort.down ? -1 : 1);
    };
    return (rows ?? [])
      .filter((r) => (status === "all" || r.status === status) && candidateName(r.id).toLowerCase().includes(term))
      .sort(compare);
  }, [rows, search, status, sort]);

  if (error) return <LoadError error={error} what="list" onRetry={refetch} />;
  if (!rows) return <Skeleton className="h-64" />;
  return (
    <Card className="p-0 sm:p-0">
      <div className="flex flex-wrap items-end gap-3 p-5">
        <h2 className="mr-auto text-lg font-semibold">Candidates</h2>
        {rows.length > 0 && (
          <>
            <Input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search by ID" aria-label="Search candidates" className="w-44" />
            <select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value as InterviewStatus | "all")} className="h-11 rounded-md border border-input bg-card px-3">
              <option value="all">All statuses</option>
              {Object.entries(STATUS_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
            <Button disabled={picked.length < 2} onClick={() => navigate(`/recruiter/jobs/${jobId}/compare?ids=${picked.join(",")}`)}>
              Compare{picked.length > 0 && ` (${picked.length})`}
            </Button>
          </>
        )}
      </div>
      {rows.length === 0 ? (
        <div className="border-t px-5 py-12 text-center text-muted-foreground">
          <Users className="mx-auto size-7" aria-hidden />
          <p className="mt-2">Nobody has applied yet. Send the interview link to get started.</p>
        </div>
      ) : (
        <div className="relative overflow-x-auto border-t" tabIndex={0} role="region" aria-label="Candidates table">
          <table className="w-full min-w-2xl text-left">
            <thead className="border-b text-sm">
              <tr>
                <th className="w-12 px-5"><span className="sr-only">Compare</span></th>
                {COLUMNS.map(({ key, label }) => {
                  const active = sort.key === key;
                  const Icon = sort.down ? ArrowDown : ArrowUp;
                  return (
                    <th key={key} aria-sort={active ? (sort.down ? "descending" : "ascending") : "none"} className="px-3 py-1 font-medium">
                      <button type="button" onClick={() => setSort({ key, down: active ? !sort.down : key !== "id" && key !== "status" })}
                              className="flex cursor-pointer items-center gap-1 rounded py-2">
                        {label} <Icon className={cn("size-3.5", !active && "invisible")} aria-hidden />
                      </button>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody className="divide-y">
              {visible.map((r) => {
                const checked = picked.includes(r.id);
                const full = !checked && picked.length >= MAX_COMPARE;
                return (
                  <tr key={r.id} className="hover:bg-muted">
                    <td className="px-5">
                      <Checkbox checked={checked} disabled={r.status !== "completed" || full} aria-label={`Compare ${candidateName(r.id)}`}
                                title={r.status !== "completed" ? "Only completed interviews can be compared" : full ? `You can compare up to ${MAX_COMPARE}` : undefined}
                                className="disabled:cursor-not-allowed disabled:opacity-40"
                                onCheckedChange={() => setPicked(checked ? picked.filter((p) => p !== r.id) : [...picked, r.id])} />
                    </td>
                    <td className="px-3 py-3"><Link to={`/recruiter/interviews/${r.id}`} className="font-medium underline underline-offset-4">{candidateName(r.id)}</Link></td>
                    <td className="px-3"><StatusBadge status={r.status} /></td>
                    <td className="px-3"><FitBar value={r.fit_score} /></td>
                    <td className="px-3 tabular-nums">{r.answered}</td>
                    <td className="px-3 whitespace-nowrap text-muted-foreground">{formatDate(r.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {visible.length === 0 && <p className="px-5 py-8 text-center text-muted-foreground">No candidates match your search.</p>}
        </div>
      )}
    </Card>
  );
}
