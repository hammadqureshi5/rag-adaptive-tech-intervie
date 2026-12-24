import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { adminApi } from "@/api/admin";
import { Badge } from "@/components/badges";
import { FileButton } from "@/components/FileButton";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Card, Field, Input, Select, Skeleton } from "@/components/ui/primitives";
import { errorMessage } from "@/lib/utils";
import { LoadError, PageTitle } from "@/pages/recruiter/RecruiterApp";

const fail = (e: unknown) => void toast.error(errorMessage(e));

export function PassagesPage() {
  const queryClient = useQueryClient();
  const passages = useQuery({ queryKey: ["passages"], queryFn: adminApi.passages });
  const { data: skills = {} } = useQuery({ queryKey: ["admin-taxonomy"], queryFn: adminApi.taxonomy });
  const status = useQuery({ queryKey: ["reindex"], queryFn: adminApi.reindexStatus, refetchInterval: (q) => (q.state.data?.state === "running" ? 700 : false) });
  const [filter, setFilter] = useState("");
  const [skill, setSkill] = useState("");
  const [title, setTitle] = useState("");
  const [tier, setTier] = useState("");
  const [stale, setStale] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);
  const running = status.data?.state === "running";

  const wasRunning = useRef(false);
  useEffect(() => {
    if (wasRunning.current && !running) {
      if (status.data?.state === "failed") toast.error(`Re-indexing failed: ${status.data.error}`);
      else {
        toast.success("Search index updated");
        setStale(false);
        void queryClient.invalidateQueries({ queryKey: ["passages"] });
      }
    }
    wasRunning.current = running;
  }, [running, status.data, queryClient]);

  const reindex = useMutation({ mutationFn: adminApi.reindex, onSuccess: (s) => queryClient.setQueryData(["reindex"], { ...s, state: "running" }), onError: fail });
  const upload = useMutation({ mutationFn: (file: File) => adminApi.uploadPassage(file, skill, title, tier), onSuccess: ({ file }) => { toast.success(`${file} uploaded`); setTitle(""); setStale(true); }, onError: fail });
  const erase = useMutation({ mutationFn: adminApi.deletePassage, onSuccess: () => { setDeleting(null); setStale(true); toast.success("File deleted"); }, onError: fail });

  if (passages.error) return <LoadError error={passages.error} what="list" onRetry={passages.refetch} />;
  const files = new Map<string, NonNullable<typeof passages.data>>();
  (passages.data ?? []).filter((p) => !filter || p.skill === filter).forEach((p) => files.set(p.source, [...(files.get(p.source) ?? []), p]));
  const used = [...new Set((passages.data ?? []).map((p) => p.skill))].sort();
  return (
    <>
      <PageTitle title="Knowledge passages">
        <Button variant={stale ? "default" : "outline"} busy={running || reindex.isPending} onClick={() => reindex.mutate()}>{!running && <RefreshCw aria-hidden />} Update search index</Button>
      </PageTitle>
      {stale && <p role="status" className="mb-4 rounded-lg bg-warning px-4 py-3 text-warning-foreground">Files have changed. Update the search index so new interviews use them.</p>}
      <Card>
        <h2 className="text-lg font-semibold">Add a passage</h2>
        <p className="max-w-prose text-muted-foreground">The AI model writes questions only from these texts, so use reliable material you are allowed to use.</p>
        <div className="mt-4 grid items-end gap-4 sm:grid-cols-[1fr_1.5fr_auto_auto]">
          <Field id="p-skill" label="Skill">
            <Select id="p-skill" className="w-full" value={skill} onChange={(e) => setSkill(e.target.value)}><option value="">Choose</option>{Object.entries(skills).map(([k, s]) => <option key={k} value={k}>{s.display}</option>)}</Select>
          </Field>
          <Field id="p-title" label="Title"><Input id="p-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} /></Field>
          <Field id="p-tier" label="Tier"><Select id="p-tier" value={tier} onChange={(e) => setTier(e.target.value)}><option value="">Any</option>{[1, 2, 3].map((t) => <option key={t}>{t}</option>)}</Select></Field>
          <FileButton label="Upload text or PDF" accept=".md,.txt,.pdf" busy={upload.isPending} onFile={(f) => (skill ? upload.mutate(f) : toast.error("Choose a skill first."))} />
        </div>
      </Card>
      <div className="mt-8 mb-4 flex flex-wrap items-center gap-3">
        <h2 className="mr-auto text-lg font-semibold">Indexed passages</h2>
        <Select aria-label="Skill" value={filter} onChange={(e) => setFilter(e.target.value)}><option value="">All skills</option>{used.map((s) => <option key={s} value={s}>{skills[s]?.display ?? s}</option>)}</Select>
      </div>
      {!passages.data ? <Skeleton className="h-96" /> : files.size === 0 ? <Card className="text-center text-muted-foreground">There are no passages here yet.</Card> : (
        <ul className="divide-y rounded-xl border bg-card">
          {[...files].map(([source, chunks]) => (
            <li key={source} className="flex items-start gap-4 px-5 py-4">
              <details className="min-w-0 flex-1">
                <summary className="cursor-pointer">
                  <span className="font-medium">{chunks[0]!.title}</span>
                  <span className="ml-2 inline-flex flex-wrap gap-2 align-middle"><Badge>{skills[chunks[0]!.skill]?.display ?? chunks[0]!.skill}</Badge>{chunks[0]!.tier && <Badge>Tier {chunks[0]!.tier}</Badge>}</span>
                  <span className="ml-2 text-sm text-muted-foreground">{chunks.length} {chunks.length === 1 ? "chunk" : "chunks"}</span>
                </summary>
                {chunks.map((c) => <div key={c.id} className="mt-3 max-w-prose rounded-lg bg-muted p-4 text-sm"><p className="font-mono text-xs text-muted-foreground">{c.id}</p><p className="mt-1 whitespace-pre-wrap">{c.text}</p></div>)}
              </details>
              <Button variant="ghost" size="icon" aria-label={`Delete ${source}`} onClick={() => setDeleting(source)}><Trash2 aria-hidden /></Button>
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog open={!!deleting} onOpenChange={() => setDeleting(null)} title="Delete this passage file?"
        actions={<><Button variant="outline" onClick={() => setDeleting(null)}>Cancel</Button><Button variant="destructive" busy={erase.isPending} onClick={() => erase.mutate(deleting!)}>Delete file</Button></>}>
        {deleting} is removed from disk. Interviews that already started keep their own copy.
      </ConfirmDialog>
    </>
  );
}
