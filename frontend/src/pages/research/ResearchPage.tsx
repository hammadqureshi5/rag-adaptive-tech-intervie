import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleSlash, Download, Info, Loader2, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { researchApi, type Cell, type RatingSet, type Run, type RunDetail, type ScriptInfo } from "@/api/admin";
import { IntervalPlot } from "@/charts/IntervalPlot";
import { Badge } from "@/components/badges";
import { FileButton } from "@/components/FileButton";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Card, Checkbox, Field, Input, Select, Skeleton } from "@/components/ui/primitives";
import { formatDate } from "@/lib/report";
import { errorMessage } from "@/lib/utils";
import { LoadError, PageTitle } from "@/pages/recruiter/RecruiterApp";

const fail = (e: unknown) => void toast.error(errorMessage(e));

export function RunStatus({ status }: { status: Run["status"] }) {
  if (status === "completed") return <Badge icon={Check} tone="good">Completed</Badge>;
  if (status === "failed") return <Badge icon={TriangleAlert} tone="warning">Failed</Badge>;
  if (status === "cancelled") return <Badge icon={CircleSlash}>Cancelled</Badge>;
  return <Badge icon={Loader2} tone="accent">Running</Badge>;
}

export function ResearchPage() {
  const scripts = useQuery({ queryKey: ["scripts"], queryFn: researchApi.scripts });
  const runs = useQuery({ queryKey: ["runs"], queryFn: researchApi.runs, refetchInterval: (q) => (q.state.data?.some((r) => r.status === "running") ? 2000 : false) });
  const sets = useQuery({ queryKey: ["rating-sets"], queryFn: researchApi.ratingSets });
  const error = scripts.error ?? runs.error ?? sets.error;
  if (error) return <LoadError error={error} what="page" onRetry={() => { void scripts.refetch(); void runs.refetch(); void sets.refetch(); }} />;
  const busy = runs.data?.some((r) => r.status === "running") ?? false;
  const title = (key: string) => scripts.data?.find((s) => s.key === key)?.title ?? key;
  return (
    <>
      <PageTitle title="Research" />
      <div className="grid gap-6 lg:grid-cols-2">
        {scripts.data?.map((s) => <ScriptCard key={s.key} script={s} busy={busy} sets={sets.data ?? []} />) ?? [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-64" />)}
      </div>
      {!!sets.data?.length && <RatingSets sets={sets.data} />}
      <h2 className="mt-10 mb-4 text-lg font-semibold">Results</h2>
      {!runs.data ? <Skeleton className="h-40" /> : runs.data.length === 0 ? <Card className="text-muted-foreground">Results appear here after the first run.</Card> : (
        <ul className="divide-y rounded-xl border bg-card">
          {runs.data.map((r) => (
            <li key={r.id} className="relative flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 first:rounded-t-xl last:rounded-b-xl hover:bg-muted">
              <Link to={`/recruiter/research/runs/${r.id}`} className="flex-1 basis-48 font-medium after:absolute after:inset-0">{title(r.script)}</Link>
              {r.options.use_sample === true && <Badge tone="warning">Sample data</Badge>}
              <RunStatus status={r.status} />
              <span className="text-sm text-muted-foreground">{formatDate(r.started_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function ScriptCard({ script: s, busy, sets }: { script: ScriptInfo; busy: boolean; sets: RatingSet[] }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [options, setOptions] = useState<Record<string, unknown>>({});
  const [sample, setSample] = useState<boolean | null>(null);
  const [asking, setAsking] = useState(false);
  const useSample = sample ?? (!s.has_file && s.has_sample);
  const set = (key: string, value: unknown) => setOptions({ ...options, [key]: value });
  const start = useMutation({
    mutationFn: () => researchApi.start({ script: s.key, use_sample: useSample, ...options }),
    onSuccess: (run) => { void queryClient.invalidateQueries({ queryKey: ["runs"] }); navigate(`/recruiter/research/runs/${run.id}`); },
    onError: fail,
  });
  const upload = useMutation({
    mutationFn: (file: File) => researchApi.uploadData(s.file!, file),
    onSuccess: ({ rows }) => { toast.success(`${rows} rows uploaded`); setSample(false); void queryClient.invalidateQueries({ queryKey: ["scripts"] }); },
    onError: fail,
  });
  const rated = sets.filter((x) => Object.keys(x.raters).length > 0);
  const missing = s.key === "generation_score" ? !options.rating_set : !!s.file && !s.file_optional && !s.has_file && !useSample;
  const id = (name: string) => `${s.key}-${name}`;
  const tick = (key: string, label: string) => (
    <div className="flex gap-3"><Checkbox id={id(key)} checked={options[key] === true} onCheckedChange={(v) => set(key, v === true)} /><label htmlFor={id(key)} className="cursor-pointer">{label}</label></div>
  );
  return (
    <Card className="flex flex-col">
      <h2 className="text-lg font-semibold">{s.title}</h2>
      <p className="text-muted-foreground">{s.description}</p>
      <div className="mt-4 mb-6 space-y-4">
        {s.file && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="text-sm"><span className="font-mono">{s.file}</span> {s.has_file ? "is uploaded" : s.file_optional ? "(optional)" : "is not uploaded yet"}</p>
            <FileButton label={s.has_file ? "Replace" : "Upload"} accept=".csv" busy={upload.isPending} onFile={(f) => upload.mutate(f)} />
          </div>
        )}
        {s.has_sample && (
          <div className="flex gap-3"><Checkbox id={id("sample")} checked={useSample} onCheckedChange={(v) => setSample(v === true)} /><label htmlFor={id("sample")} className="cursor-pointer">Use made-up sample data (for trying it out only)</label></div>
        )}
        {s.key === "scoring" && (
          <>
            <Field id={id("max")} label="Highest expert score" help="For example 5 if experts scored from 0 to 5."><Input id={id("max")} type="number" min={0.1} step="any" className="w-28" defaultValue={1} onChange={(e) => set("expert_max", Number(e.target.value) || 1)} /></Field>
            {tick("with_bert", "Include the BERT baseline (slow on this computer)")}
            {tick("llm_judge", "Include the LLM judge (sends the test answers to the AI model)")}
          </>
        )}
        {s.key === "generation_export" && <Field id={id("n")} label="Skills per CV and job pair"><Input id={id("n")} type="number" min={1} max={12} className="w-28" defaultValue={3} onChange={(e) => set("per_pair", Number(e.target.value) || 3)} /></Field>}
        {s.key === "generation_score" && (
          rated.length === 0 ? <p className="text-sm">Make questions and rate them first.</p> : (
            <Field id={id("set")} label="Rated questions">
              <Select id={id("set")} value={String(options.rating_set ?? "")} onChange={(e) => set("rating_set", e.target.value)}><option value="" disabled>Choose</option>{rated.map((x) => <option key={x.id} value={x.id}>{formatDate(x.created_at)}, {Object.keys(x.raters).length} rater(s)</option>)}</Select>
            </Field>
          )
        )}
        {s.key === "adaptive" && (
          <div className="flex flex-wrap gap-4">
            <Field id={id("sim")} label="Simulated candidates"><Input id={id("sim")} type="number" min={0} max={5000} className="w-28" defaultValue={400} onChange={(e) => set("simulate", Number(e.target.value))} /></Field>
            <Field id={id("level")} label="Level"><Select id={id("level")} defaultValue="mid" onChange={(e) => set("seniority", e.target.value)}>{["intern", "junior", "mid", "senior", "lead"].map((l) => <option key={l}>{l}</option>)}</Select></Field>
          </div>
        )}
      </div>
      <Button className="mt-auto self-start" disabled={busy || missing} busy={start.isPending} onClick={() => (options.llm_judge ? setAsking(true) : start.mutate())}>{busy ? "Another run is in progress" : "Run"}</Button>
      <ConfirmDialog open={asking} onOpenChange={setAsking} title="Send answers to the AI model?"
        actions={<><Button variant="outline" onClick={() => setAsking(false)}>Cancel</Button><Button onClick={() => { setAsking(false); start.mutate(); }}>Send and run</Button></>}>
        The LLM judge sends every test answer in the dataset to the configured model. Check that your participants' consent allows this. With Claude, it is also billed.
      </ConfirmDialog>
    </Card>
  );
}

function RatingSets({ sets }: { sets: RatingSet[] }) {
  const queryClient = useQueryClient();
  const load = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) => researchApi.importRatings(id, file),
    onSuccess: (r) => {
      if (r.errors.length) toast.warning(`${r.imported} ratings loaded, ${r.errors.length} skipped`, { description: r.errors.slice(0, 3).join(" ") });
      else toast.success(`${r.imported} ratings loaded`);
      void queryClient.invalidateQueries({ queryKey: ["rating-sets"] });
    },
    onError: fail,
  });
  return (
    <>
      <h2 className="mt-10 mb-1 text-lg font-semibold">Questions to rate</h2>
      <p className="mb-4 max-w-prose text-muted-foreground">Raters who should not have access to this site can fill in the sheet as a CSV instead.</p>
      <ul className="space-y-3">
        {sets.map((s) => (
          <li key={s.id}>
            <Card className="flex flex-wrap items-center gap-3 p-5 sm:p-5">
              <div className="flex-1 basis-60"><p className="font-medium">{s.items} questions, made {formatDate(s.created_at)}</p>
                <p className="text-sm text-muted-foreground">{Object.entries(s.raters).map(([r, n]) => `${r}: ${n} rated`).join(", ") || "No ratings yet"}</p></div>
              <Button size="sm" asChild><Link to={`/recruiter/research/rate/${s.id}`}>Rate here</Link></Button>
              <Button size="sm" variant="outline" onClick={() => researchApi.download(s.id, "rating_sheet.csv").catch(fail)}><Download aria-hidden /> Blank sheet</Button>
              <FileButton label="Load filled sheet" accept=".csv" busy={load.isPending} onFile={(file) => load.mutate({ id: s.id, file })} />
              <Button size="sm" variant="ghost" onClick={() => researchApi.downloadRatings(s.id).catch(fail)}>All ratings</Button>
            </Card>
          </li>
        ))}
      </ul>
    </>
  );
}

const cell = (v: Cell, column: string) => (v === null ? "–" : typeof v !== "number" ? v : Number.isInteger(v) ? v : column.startsWith("p ") && v < 0.001 ? "<0.001" : v.toFixed(3));

export function RunPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const { data: run, error, refetch } = useQuery({ queryKey: ["run", id], queryFn: () => researchApi.run(id), refetchInterval: (q) => (q.state.data?.status === "running" ? 1500 : false) });
  const { data: scripts } = useQuery({ queryKey: ["scripts"], queryFn: researchApi.scripts });
  const cancel = useMutation({ mutationFn: () => researchApi.cancel(id), onSuccess: () => refetch(), onError: fail });
  const apply = useMutation({ mutationFn: () => researchApi.useCalibration(id), onSuccess: () => { toast.success("New interviews now use this calibration"); void queryClient.invalidateQueries({ queryKey: ["settings"] }); }, onError: fail });
  if (error) return <LoadError error={error} what="run" onRetry={refetch} />;
  if (!run) return <Skeleton className="h-96" />;
  return (
    <>
      <PageTitle back={{ to: "/recruiter/research", label: "Research" }} title={scripts?.find((s) => s.key === run.script)?.title ?? "Results"}><RunStatus status={run.status} /></PageTitle>
      {run.status === "running" && (
        <Card><p role="status" className="flex items-center gap-3 font-medium"><Loader2 className="size-5 animate-spin text-primary" aria-hidden /> Running. You can leave this page.</p>
          <pre className="mt-4 max-h-64 overflow-auto rounded-md bg-muted p-4 text-sm whitespace-pre-wrap" tabIndex={0} aria-label="Progress">{run.log.trim() || "Starting"}</pre>
          <Button variant="outline" size="sm" className="mt-4" busy={cancel.isPending} onClick={() => cancel.mutate()}>Stop</Button></Card>
      )}
      {run.status === "failed" && (
        <Card><h2 className="text-lg font-semibold">The run stopped</h2><p role="alert" className="mt-2 wrap-anywhere">{run.error}</p>
          <details className="mt-4"><summary className="w-fit cursor-pointer text-sm font-medium">Full output</summary><pre className="mt-2 max-h-96 overflow-auto rounded-md bg-muted p-4 text-sm whitespace-pre-wrap" tabIndex={0}>{run.log}</pre></details></Card>
      )}
      {run.summary && <Summary run={run} summary={run.summary} onApply={() => apply.mutate()} applying={apply.isPending} />}
    </>
  );
}

function Summary({ run, summary, onApply, applying }: { run: RunDetail; summary: NonNullable<RunDetail["summary"]>; onApply: () => void; applying: boolean }) {
  return (
    <div className="space-y-6">
      {summary.synthetic && (
        <p className="flex gap-2 rounded-lg bg-warning px-4 py-3 text-warning-foreground"><Info className="mt-1 size-4 shrink-0" aria-hidden />
          <span><strong className="font-semibold">Made-up data or a mock model.</strong> These numbers only show that the evaluation works. Do not report them.</span></p>
      )}
      {summary.plots.length > 0 && <Card><p className="mb-6 text-sm text-muted-foreground">Dots are estimates and lines are 95% intervals.</p><div className="space-y-10">{summary.plots.map((p) => <IntervalPlot key={p.title} plot={p} />)}</div></Card>}
      {summary.tables.map((t) => (
        <Card key={t.name}>
          <div className="flex flex-wrap items-start gap-2">
            <h2 className="mr-auto max-w-prose text-lg font-semibold">{t.title}</h2>
            {["csv", "tex"].map((ext) => <Button key={ext} variant="outline" size="sm" onClick={() => researchApi.download(run.id, `${t.name}.${ext}`).catch(fail)}><Download aria-hidden /> {ext === "csv" ? "CSV" : "LaTeX"}</Button>)}
          </div>
          <div className="mt-4 relative overflow-x-auto" tabIndex={0} role="region" aria-label={t.title}>
            <table className="w-full text-left text-sm">
              <thead className="border-b"><tr>{t.columns.map((c, i) => <th key={i} className="py-2 pr-5 align-bottom font-medium">{c}</th>)}</tr></thead>
              <tbody className="divide-y tabular-nums">{t.rows.map((row, i) => <tr key={i}>{row.map((v, j) => (j === 0 ? <th key={j} scope="row" className="py-2 pr-5 font-medium">{v}</th> : <td key={j} className="pr-5">{cell(v, t.columns[j]!)}</td>))}</tr>)}</tbody>
            </table>
          </div>
          {t.note && <p className="mt-3 max-w-prose text-sm text-muted-foreground">{t.note}</p>}
        </Card>
      ))}
      {run.has_calibration && (
        <Card><h2 className="text-lg font-semibold">Calibration</h2>
          <p className="mt-1 max-w-prose">This run fitted a mapping from raw similarity to the experts' scale, using the training participants only. {summary.synthetic && "It comes from made-up data, so it cannot be used for interviews."}</p>
          <Button className="mt-4" disabled={summary.synthetic} busy={applying} onClick={onApply}>Use it for new interviews</Button></Card>
      )}
      {summary.notes.length > 0 && <Card><h2 className="text-lg font-semibold">Notes</h2><ul className="mt-2 max-w-prose list-disc space-y-1.5 pl-5 wrap-anywhere">{summary.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></Card>}
      <p className="text-sm text-muted-foreground">Seed {summary.seed}. Run ID {run.id}.</p>
    </div>
  );
}
