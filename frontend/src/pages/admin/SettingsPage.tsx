import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { adminApi, type SettingsReply, type SettingsValues } from "@/api/admin";
import { researchApi } from "@/api/admin";
import { Button } from "@/components/ui/button";
import { Card, Checkbox, Field, Input, Select, Skeleton } from "@/components/ui/primitives";
import { errorMessage } from "@/lib/utils";
import { LoadError, PageTitle } from "@/pages/recruiter/RecruiterApp";

type Spec = { path: string; label: string; help?: string } & (
  | { type: "number"; step: number; scale?: number }
  | { type: "choice"; options: [string, string][] }
  | { type: "text" }
  | { type: "switch" }
);
const GROUPS: { title: string; fields: Spec[] }[] = [
  { title: "Adaptive rules", fields: [
    { path: "adaptive.alpha", label: "Weight of the newest answer (α)", type: "number", step: 0.05 },
    { path: "adaptive.tau_high", label: "Move up a tier at (τ high)", type: "number", step: 0.05 },
    { path: "adaptive.tau_low", label: "Move down a tier at (τ low)", type: "number", step: 0.05 },
    { path: "adaptive.epsilon", label: "Settled when P changes by less than (ε)", type: "number", step: 0.01 },
  ] },
  { title: "Interview length", fields: [
    ...["intern", "junior", "mid", "senior", "lead"].map((s): Spec => ({ path: `planner.budgets.${s}`, label: `Questions, ${s} level`, type: "number", step: 1 })),
    { path: "planner.max_questions_per_skill", label: "Most questions per skill", type: "number", step: 1 },
    { path: "adaptive.question_time_limit_s", label: "Minutes per question", type: "number", step: 0.5, scale: 60 },
    { path: "adaptive.session_time_limit_s", label: "Minutes per interview", type: "number", step: 1, scale: 60 },
  ] },
  { title: "Questions and scoring", fields: [
    { path: "generation.mode", label: "Where questions come from", type: "choice", options: [["hybrid", "Bank first, then generated"], ["bank_only", "Bank only"], ["generate_only", "Always generated, with passages"], ["generate_no_retrieval", "Always generated, no passages"]] },
    { path: "generation.theta", label: "Use a bank question at a match of (θ)", type: "number", step: 0.01 },
    { path: "scoring.covered_threshold", label: "Key point counts as covered at", help: "Only changes what is shown, not the score.", type: "number", step: 0.05 },
    { path: "report.headline_estimate", label: "Headline fit score", type: "choice", options: [["p_t", "Final P (starts from the CV)"], ["evidence_only", "Answers only"]] },
  ] },
  { title: "AI model", fields: [
    { path: "llm.provider", label: "Provider", type: "choice", options: [["mock", "Mock (testing only)"], ["ollama", "Ollama on this computer"], ["anthropic", "Claude API"]] },
    { path: "llm.ollama_model", label: "Ollama model", type: "text" },
    { path: "llm.anthropic_model", label: "Claude model", type: "text" },
  ] },
  { title: "Candidates and privacy", fields: [
    { path: "candidate.show_skill", label: "Show the skill of each question", type: "switch" },
    { path: "candidate.show_scores", label: "Show scores to candidates", type: "switch" },
    { path: "candidate.show_feedback", label: "Show feedback at the end", type: "switch" },
    { path: "candidate.show_survey", label: "Offer the experience survey", type: "switch" },
    { path: "privacy.store_raw_cv", label: "Keep an encrypted copy of the original CV", help: "Only for candidates who also agree. Needs INTERVIEW_CV_KEY on the server.", type: "switch" },
  ] },
];

const read = (values: SettingsValues, path: string) => path.split(".").reduce<unknown>((node, key) => (node as Record<string, unknown>)[key], values);
/** {"a.b": 1} -> {a: {b: 1}} */
export function nest(flat: Record<string, unknown>): SettingsValues {
  const root: Record<string, unknown> = {};
  for (const [path, value] of Object.entries(flat)) {
    const keys = path.split(".");
    const node = keys.slice(0, -1).reduce((n, k) => (n[k] ??= {}) as Record<string, unknown>, root);
    node[keys.at(-1)!] = value;
  }
  return root as SettingsValues;
}

export function SettingsPage() {
  const { data, error, refetch } = useQuery({ queryKey: ["settings"], queryFn: adminApi.settings });
  if (error) return <LoadError error={error} what="page" onRetry={refetch} />;
  return (
    <>
      <PageTitle title="Settings" />
      {data ? <SettingsForm key={JSON.stringify(data.values)} data={data} /> : <Skeleton className="h-96" />}
    </>
  );
}

function SettingsForm({ data }: { data: SettingsReply }) {
  const queryClient = useQueryClient();
  const [changes, setChanges] = useState<Record<string, unknown>>({});
  const save = useMutation({ mutationFn: () => adminApi.saveSettings(nest(changes)), onSuccess: (reply) => { queryClient.setQueryData(["settings"], reply); toast.success("Settings saved"); } });
  const current = (path: string) => (path in changes ? changes[path] : read(data.values, path));
  const change = (path: string, value: unknown) => {
    const { [path]: _, ...rest } = changes;
    setChanges(value === read(data.values, path) ? rest : { ...rest, [path]: value });
  };
  const count = Object.keys(changes).length;
  const invalid = Object.values(changes).some((v) => typeof v === "number" && Number.isNaN(v));

  const control = (f: Spec, id: string) => {
    const value = current(f.path);
    if (f.type === "choice") return <Select id={id} className="w-full" value={String(value)} onChange={(e) => change(f.path, e.target.value)}>{f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>;
    if (f.type === "text") return <Input id={id} value={String(value)} onChange={(e) => change(f.path, e.target.value)} />;
    const scale = f.type === "number" ? (f.scale ?? 1) : 1;
    return <Input id={id} type="number" min={0} step={f.type === "number" ? f.step : 1} value={Number.isNaN(value) ? "" : Number(value) / scale} onChange={(e) => change(f.path, e.target.value === "" ? NaN : Number(e.target.value) * scale)} />;
  };
  return (
    <div className="space-y-6">
      <p className="max-w-prose text-muted-foreground">Changes apply to interviews prepared from now on. Interviews already prepared keep the settings they started with.</p>
      {GROUPS.map((group) => (
        <Card key={group.title}>
          <h2 className="text-lg font-semibold">{group.title}</h2>
          <div className="mt-4 grid items-end gap-x-6 gap-y-5 sm:grid-cols-2 lg:grid-cols-3">
            {group.fields.map((f) => {
              const id = f.path.replaceAll(".", "-");
              return f.type === "switch" ? (
                <div key={f.path} className="flex gap-3 self-start">
                  <Checkbox id={id} checked={current(f.path) === true} onCheckedChange={(v) => change(f.path, v === true)} aria-describedby={f.help && `${id}-help`} />
                  <div><label htmlFor={id} className="cursor-pointer">{f.label}</label>{f.help && <p id={`${id}-help`} className="text-sm text-muted-foreground">{f.help}</p>}</div>
                </div>
              ) : <Field key={f.path} id={id} label={f.label} help={f.help}>{control(f, id)}</Field>;
            })}
          </div>
          {group.title === "AI model" && <ModelTest unsaved={count > 0} external={current("llm.provider") === "anthropic"} />}
          {group.title === "Questions and scoring" && <CalibrationStatus calibrated={data.calibrated} />}
        </Card>
      ))}
      <div className="sticky bottom-0 -mx-4 flex flex-wrap items-center gap-3 border-t bg-background px-4 py-4">
        <Button disabled={count === 0 || invalid} busy={save.isPending} onClick={() => save.mutate()}>Save {count > 0 && `${count} ${count === 1 ? "change" : "changes"}`}</Button>
        {count > 0 && <Button variant="ghost" onClick={() => { setChanges({}); save.reset(); }}>Undo</Button>}
        <p role="alert" className="text-destructive">{invalid ? "Fill in every number." : save.error && errorMessage(save.error)}</p>
      </div>
    </div>
  );
}

function ModelTest({ unsaved, external }: { unsaved: boolean; external: boolean }) {
  const test = useMutation({ mutationFn: adminApi.testModel });
  return (
    <div className="mt-6 border-t pt-5">
      {external && <p className="mb-4 max-w-prose rounded-lg bg-warning px-4 py-3 text-warning-foreground">Claude is an external service. The redacted CV text and job description are sent to it, and use is billed to your account.</p>}
      <Button variant="outline" size="sm" busy={test.isPending} disabled={unsaved} onClick={() => test.mutate()}>Test the model</Button>
      <p role="status" className="mt-3 min-h-6 max-w-prose text-sm">
        {unsaved ? "Save your changes before testing."
          : test.isPending ? "Sending a short made-up CV. A local model can take a minute."
          : test.error ? errorMessage(test.error)
          : test.data?.ok ? `Working: ${test.data.model} answered in ${test.data.latency_s!.toFixed(1)} s and found ${test.data.skills!.join(", ") || "no skills"}.`
          : test.data && `Not working: ${test.data.message}`}
      </p>
    </div>
  );
}

function CalibrationStatus({ calibrated }: { calibrated: boolean }) {
  const queryClient = useQueryClient();
  const remove = useMutation({ mutationFn: researchApi.removeCalibration, onSuccess: () => { toast.success("Calibration removed"); void queryClient.invalidateQueries({ queryKey: ["settings"] }); }, onError: (e) => toast.error(errorMessage(e)) });
  return (
    <div className="mt-6 flex flex-wrap items-center gap-3 border-t pt-5">
      <p className="max-w-prose"><strong className="font-medium">{calibrated ? "Scores are calibrated." : "Scores are not calibrated."}</strong>{" "}
        {calibrated ? "New interviews use the mapping fitted on expert scores." : "Run “Scoring agreement” under Research with expert scores, then apply its calibration."}</p>
      {calibrated && <Button variant="outline" size="sm" busy={remove.isPending} onClick={() => remove.mutate()}>Remove calibration</Button>}
    </div>
  );
}
