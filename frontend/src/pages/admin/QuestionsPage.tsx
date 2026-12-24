import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Pencil, Plus, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { adminApi, BLOOMS, type BankQuestion, type GeneratedItem, type ImportResult, type TaxonomyEntry } from "@/api/admin";
import { Badge } from "@/components/badges";
import { FileButton } from "@/components/FileButton";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, FormDialog } from "@/components/ui/dialog";
import { Card, Field, Input, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { capitalise } from "@/lib/report";
import { cn, errorMessage } from "@/lib/utils";
import { LoadError, PageTitle } from "@/pages/recruiter/RecruiterApp";

const PAGE = 25;
const fail = (e: unknown) => void toast.error(errorMessage(e));

export function QuestionsPage() {
  const [tab, setTab] = useState<"bank" | "review">("bank");
  const pending = useQuery({ queryKey: ["generated"], queryFn: adminApi.generated });
  const { data: skills = {} } = useQuery({ queryKey: ["admin-taxonomy"], queryFn: adminApi.taxonomy });
  return (
    <>
      <PageTitle title="Questions" />
      <div className="mb-6 flex gap-2" role="group" aria-label="View">
        {(["bank", "review"] as const).map((key) => (
          <Button key={key} variant="outline" aria-pressed={tab === key} onClick={() => setTab(key)} className={cn(tab === key && "border-primary bg-accent text-accent-foreground hover:bg-accent")}>
            {key === "bank" ? "Question bank" : `Waiting for review${pending.data ? ` (${pending.data.length})` : ""}`}
          </Button>
        ))}
      </div>
      {tab === "bank" ? <Bank skills={skills} /> : pending.error ? <LoadError error={pending.error} what="list" onRetry={pending.refetch} /> : <Review items={pending.data} skills={skills} />}
    </>
  );
}

const blank: BankQuestion = {
  id: "", question: "", skill: "", domain: "", tier: 1, bloom_level: "understand", reference_answers: [""], key_points: [{ text: "", weight: 1 }], source: "curated",
};

function Bank({ skills }: { skills: Record<string, TaxonomyEntry> }) {
  const queryClient = useQueryClient();
  const { data, error, refetch } = useQuery({ queryKey: ["questions"], queryFn: adminApi.questions });
  const [filter, setFilter] = useState({ text: "", skill: "", tier: "", source: "" });
  const [shown, setShown] = useState(PAGE);
  const [editing, setEditing] = useState<{ question: BankQuestion; isNew: boolean } | null>(null);
  const [deleting, setDeleting] = useState<BankQuestion | null>(null);
  const [preview, setPreview] = useState<{ file: File; result: ImportResult } | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["questions"] });
  const erase = useMutation({ mutationFn: (id: string) => adminApi.deleteQuestion(id), onSuccess: () => { setDeleting(null); toast.success("Question deleted"); void refresh(); }, onError: fail });
  const check = useMutation({ mutationFn: (file: File) => adminApi.importQuestions(file, true), onSuccess: (result, file) => setPreview({ file, result }), onError: fail });
  const load = useMutation({ mutationFn: (file: File) => adminApi.importQuestions(file, false), onSuccess: (r) => { setPreview(null); toast.success(`${r.imported} questions added`); void refresh(); }, onError: fail });

  const rows = useMemo(() => {
    const term = filter.text.trim().toLowerCase();
    return (data ?? []).filter((q) => (!filter.skill || q.skill === filter.skill) && (!filter.tier || q.tier === Number(filter.tier)) && (!filter.source || q.source === filter.source)
      && (!term || q.question.toLowerCase().includes(term) || q.id.toLowerCase().includes(term)));
  }, [data, filter]);
  const set = (change: Partial<typeof filter>) => { setFilter({ ...filter, ...change }); setShown(PAGE); };
  if (error) return <LoadError error={error} what="list" onRetry={refetch} />;
  if (!data) return <Skeleton className="h-96" />;
  const used = [...new Set(data.map((q) => q.skill))].sort();
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Input type="search" placeholder="Search" aria-label="Search questions" className="w-52" value={filter.text} onChange={(e) => set({ text: e.target.value })} />
        <Select aria-label="Skill" value={filter.skill} onChange={(e) => set({ skill: e.target.value })}>
          <option value="">All skills</option>
          {used.map((s) => <option key={s} value={s}>{skills[s]?.display ?? s}</option>)}
        </Select>
        <Select aria-label="Tier" value={filter.tier} onChange={(e) => set({ tier: e.target.value })}>
          <option value="">All tiers</option>{[1, 2, 3].map((t) => <option key={t} value={t}>Tier {t}</option>)}
        </Select>
        <Select aria-label="Source" value={filter.source} onChange={(e) => set({ source: e.target.value })}>
          <option value="">All sources</option><option value="curated">Written by people</option><option value="generated">Generated, approved</option>
        </Select>
        <div className="ml-auto flex gap-2">
          <FileButton label="Import CSV" accept=".csv" busy={check.isPending} onFile={(f) => check.mutate(f)} />
          <Button size="sm" onClick={() => setEditing({ question: blank, isNew: true })}><Plus aria-hidden /> Add question</Button>
        </div>
      </div>
      <p className="mb-2 text-sm text-muted-foreground" role="status">{rows.length} of {data.length} questions</p>
      {rows.length === 0 ? <Card className="text-center text-muted-foreground">No questions match these filters.</Card> : (
        <ul className="divide-y rounded-xl border bg-card">
          {rows.slice(0, shown).map((q) => (
            <li key={q.id} className="flex items-start gap-4 px-5 py-4">
              <div className="min-w-0 flex-1">
                <p className="font-medium">{q.question}</p>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <Badge>{skills[q.skill]?.display ?? q.skill}</Badge><Badge>Tier {q.tier}</Badge>
                  {q.source === "generated" && <Badge tone="accent">Generated</Badge>}
                  <span className="text-sm text-muted-foreground">{capitalise(q.bloom_level)}, {q.key_points.length} key points</span>
                </div>
              </div>
              <Button variant="ghost" size="icon" aria-label={`Edit ${q.id}`} onClick={() => setEditing({ question: q, isNew: false })}><Pencil aria-hidden /></Button>
              <Button variant="ghost" size="icon" aria-label={`Delete ${q.id}`} onClick={() => setDeleting(q)}><Trash2 aria-hidden /></Button>
            </li>
          ))}
        </ul>
      )}
      {rows.length > shown && <Button variant="outline" className="mt-4" onClick={() => setShown(shown + PAGE)}>Show more</Button>}

      {editing && (
        <QuestionForm title={editing.isNew ? "Add a question" : "Edit question"} start={editing.question} isNew={editing.isNew} skills={skills} onClose={() => setEditing(null)}
                      onSave={(q) => (editing.isNew ? adminApi.addQuestion(q) : adminApi.editQuestion(q))}
                      onSaved={() => { setEditing(null); toast.success("Question saved"); void refresh(); }} />
      )}
      <ConfirmDialog open={!!deleting} onOpenChange={() => setDeleting(null)} title="Delete this question?"
        actions={<><Button variant="outline" onClick={() => setDeleting(null)}>Cancel</Button><Button variant="destructive" busy={erase.isPending} onClick={() => erase.mutate(deleting!.id)}>Delete question</Button></>}>
        {deleting?.question} Interviews that already used it are not affected.
      </ConfirmDialog>
      {preview && (
        <FormDialog title="Import questions" onClose={() => setPreview(null)}>
          <p className="mt-3">{preview.result.valid} {preview.result.valid === 1 ? "question is" : "questions are"} ready to add from {preview.file.name}.</p>
          {preview.result.errors.length > 0 && (
            <>
              <p className="mt-4 font-medium">{preview.result.errors.length} rows will be skipped:</p>
              <ul className="mt-2 max-h-64 list-disc space-y-1 overflow-y-auto pl-5 text-sm" tabIndex={0}>{preview.result.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
            </>
          )}
          <div className="mt-6 flex justify-end gap-3">
            <Button variant="outline" onClick={() => setPreview(null)}>Cancel</Button>
            <Button disabled={preview.result.valid === 0} busy={load.isPending} onClick={() => load.mutate(preview.file)}>Add {preview.result.valid} questions</Button>
          </div>
        </FormDialog>
      )}
    </>
  );
}

interface QuestionFormProps {
  title: string;
  start: BankQuestion;
  isNew: boolean;
  skills: Record<string, TaxonomyEntry>;
  onClose: () => void;
  onSave: (q: BankQuestion) => Promise<unknown>;
  onSaved: () => void;
  saveLabel?: string;
}

function QuestionForm({ title, start, isNew, skills, onClose, onSave, onSaved, saveLabel = "Save question" }: QuestionFormProps) {
  const [q, setQ] = useState(start);
  const save = useMutation({
    mutationFn: () => onSave({ ...q, reference_answers: q.reference_answers.map((r) => r.trim()).filter(Boolean), key_points: q.key_points.filter((k) => k.text.trim()) }),
    onSuccess: onSaved,
  });
  const setPoint = (i: number, change: Partial<BankQuestion["key_points"][0]>) => setQ({ ...q, key_points: q.key_points.map((k, j) => (j === i ? { ...k, ...change } : k)) });
  const ready = q.id.trim() && q.question.trim() && q.skill && q.reference_answers.some((r) => r.trim()) && q.key_points.some((k) => k.text.trim()) && q.key_points.every((k) => k.weight > 0);
  return (
    <FormDialog title={title} onClose={onClose}>
      <form className="mt-4 space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        {isNew && <Field id="q-id" label="ID" help="Short and unique, such as python-t1-6."><Input id="q-id" value={q.id} onChange={(e) => setQ({ ...q, id: e.target.value })} maxLength={60} /></Field>}
        <Field id="q-text" label="Question"><Textarea id="q-text" className="min-h-20" value={q.question} onChange={(e) => setQ({ ...q, question: e.target.value })} /></Field>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field id="q-skill" label="Skill">
            <Select id="q-skill" className="w-full" value={q.skill} onChange={(e) => setQ({ ...q, skill: e.target.value, domain: "" })}>
              <option value="" disabled>Choose</option>
              {Object.entries(skills).map(([key, s]) => <option key={key} value={key}>{s.display}</option>)}
            </Select>
          </Field>
          <Field id="q-tier" label="Tier">
            <Select id="q-tier" className="w-full" value={q.tier} onChange={(e) => setQ({ ...q, tier: Number(e.target.value) })}><option value={1}>1 Beginner</option><option value={2}>2 Intermediate</option><option value={3}>3 Advanced</option></Select>
          </Field>
          <Field id="q-bloom" label="Bloom level">
            <Select id="q-bloom" className="w-full" value={q.bloom_level} onChange={(e) => setQ({ ...q, bloom_level: e.target.value as BankQuestion["bloom_level"] })}>{BLOOMS.map((b) => <option key={b} value={b}>{capitalise(b)}</option>)}</Select>
          </Field>
        </div>
        <fieldset>
          <legend className="font-medium">Reference answers</legend>
          {q.reference_answers.map((r, i) => (
            <Textarea key={i} className="mt-2 min-h-24" aria-label={`Reference answer ${i + 1}`} value={r} onChange={(e) => setQ({ ...q, reference_answers: q.reference_answers.map((x, j) => (j === i ? e.target.value : x)) })} />
          ))}
          <Button variant="ghost" size="sm" className="mt-1" onClick={() => setQ({ ...q, reference_answers: [...q.reference_answers, ""] })}><Plus aria-hidden /> Another answer</Button>
        </fieldset>
        <fieldset>
          <legend className="font-medium">Key points</legend>
          <p className="text-sm text-muted-foreground">One idea each, as a full sentence. Answers are scored against these.</p>
          {q.key_points.map((k, i) => (
            <div key={i} className="mt-2 flex gap-2">
              <Input aria-label={`Key point ${i + 1}`} value={k.text} onChange={(e) => setPoint(i, { text: e.target.value })} />
              <Input type="number" min={0.1} step={0.1} className="w-20 shrink-0" aria-label={`Weight of key point ${i + 1}`} value={k.weight} onChange={(e) => setPoint(i, { weight: Number(e.target.value) })} />
              <Button variant="ghost" size="icon" aria-label={`Remove key point ${i + 1}`} disabled={q.key_points.length === 1} onClick={() => setQ({ ...q, key_points: q.key_points.filter((_, j) => j !== i) })}><X aria-hidden /></Button>
            </div>
          ))}
          <Button variant="ghost" size="sm" className="mt-1" onClick={() => setQ({ ...q, key_points: [...q.key_points, { text: "", weight: 1 }] })}><Plus aria-hidden /> Another key point</Button>
        </fieldset>
        <p role="alert" className="min-h-6 text-destructive">{save.error && errorMessage(save.error)}</p>
        <div className="flex justify-end gap-3"><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={!ready} busy={save.isPending}>{saveLabel}</Button></div>
      </form>
    </FormDialog>
  );
}

const asBank = (g: GeneratedItem): BankQuestion => ({
  id: g.id, question: g.payload.text, skill: g.skill, domain: "", tier: g.tier, bloom_level: g.payload.bloom_level, reference_answers: g.payload.reference_answers,
  key_points: g.payload.key_points.map(({ text, weight }) => ({ text, weight })), source: "generated",
});

function Review({ items, skills }: { items: GeneratedItem[] | undefined; skills: Record<string, TaxonomyEntry> }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<GeneratedItem | null>(null);
  const [shown, setShown] = useState(10);
  const refresh = () => { void queryClient.invalidateQueries({ queryKey: ["generated"] }); void queryClient.invalidateQueries({ queryKey: ["questions"] }); };
  const approve = useMutation({ mutationFn: (id: string) => adminApi.approve(id, null), onSuccess: () => { toast.success("Added to the bank"); refresh(); }, onError: fail });
  const reject = useMutation({ mutationFn: adminApi.reject, onSuccess: () => { toast.success("Question rejected"); refresh(); }, onError: fail });
  if (!items) return <Skeleton className="h-96" />;
  if (items.length === 0) return <Card className="text-center text-muted-foreground">Nothing is waiting. Questions written by the AI model during interviews appear here.</Card>;
  const busy = approve.isPending || reject.isPending;
  return (
    <>
      <p className="mb-4 max-w-prose text-muted-foreground">Check that each question is correct, and that nothing in it reveals details about the candidate it was written for.</p>
      <ul className="space-y-4">
        {items.slice(0, shown).map((g) => (
          <li key={g.id}>
            <Card>
              <div className="flex flex-wrap gap-2"><Badge>{skills[g.skill]?.display ?? g.skill}</Badge><Badge>Tier {g.tier}</Badge>{g.payload.provenance.model && <Badge>{g.payload.provenance.model}</Badge>}</div>
              <h2 className="mt-3 max-w-prose text-lg font-semibold">{g.payload.text}</h2>
              <p className="mt-2 max-w-prose">{g.payload.reference_answers[0]}</p>
              <ul className="mt-3 max-w-prose list-disc space-y-1 pl-5">{g.payload.key_points.map((k, i) => <li key={i}>{k.text}{k.source_passage_ids.length > 0 && <span className="text-sm text-muted-foreground"> (from {k.source_passage_ids.join(", ")})</span>}</li>)}</ul>
              {g.payload.passages.length > 0 && (
                <details className="mt-3"><summary className="w-fit cursor-pointer text-sm font-medium">Passages the model was given</summary>
                  {g.payload.passages.map((p) => <div key={p.id} className="mt-2 max-w-prose rounded-lg bg-muted p-4 text-sm"><p className="font-medium">{p.id}</p><p>{p.text}</p></div>)}
                </details>
              )}
              <div className="mt-5 flex flex-wrap gap-2">
                <Button size="sm" disabled={busy} onClick={() => approve.mutate(g.id)}><Check aria-hidden /> Approve</Button>
                <Button size="sm" variant="outline" disabled={busy} onClick={() => setEditing(g)}><Pencil aria-hidden /> Edit, then approve</Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => reject.mutate(g.id)}><X aria-hidden /> Reject</Button>
              </div>
            </Card>
          </li>
        ))}
      </ul>
      {items.length > shown && <Button variant="outline" className="mt-4" onClick={() => setShown(shown + 10)}>Show more</Button>}
      {editing && <QuestionForm title="Edit and approve" start={asBank(editing)} isNew={false} skills={skills} saveLabel="Approve" onClose={() => setEditing(null)}
                                onSave={(q) => adminApi.approve(editing.id, q)} onSaved={() => { setEditing(null); toast.success("Added to the bank"); refresh(); }} />}
    </>
  );
}
