import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { adminApi, type TaxonomyEntry } from "@/api/admin";
import { Button } from "@/components/ui/button";
import { FormDialog } from "@/components/ui/dialog";
import { Card, Field, Input, Skeleton } from "@/components/ui/primitives";
import { capitalise } from "@/lib/report";
import { errorMessage } from "@/lib/utils";
import { LoadError, PageTitle } from "@/pages/recruiter/RecruiterApp";

export const skillKey = (name: string) =>
  name.trim().toLowerCase().replace(/\+/g, "p").replace(/#/g, "sharp").replace(/[^a-z0-9]+/g, "_").replace(/^[^a-z]+|_+$/g, "");

export function TaxonomyPage() {
  const queryClient = useQueryClient();
  const { data, error, refetch } = useQuery({ queryKey: ["admin-taxonomy"], queryFn: adminApi.taxonomy });
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<{ id: string | null; entry: TaxonomyEntry } | null>(null);
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-taxonomy"] });
    void queryClient.invalidateQueries({ queryKey: ["taxonomy"] });
  };
  const erase = useMutation({ mutationFn: adminApi.deleteSkill, onSuccess: () => { toast.success("Skill deleted"); refresh(); }, onError: (e) => toast.error(errorMessage(e)) });
  if (error) return <LoadError error={error} what="list" onRetry={refetch} />;
  const term = search.trim().toLowerCase();
  const rows = Object.entries(data ?? {}).filter(([key, s]) => !term || [key, s.display, s.domain, ...s.aliases].some((t) => t.toLowerCase().includes(term)));
  return (
    <>
      <PageTitle title="Skills"><Button onClick={() => setEditing({ id: null, entry: { display: "", aliases: [], domain: "" } })}><Plus aria-hidden /> Add skill</Button></PageTitle>
      <p className="mb-4 max-w-prose text-muted-foreground">Other names let the system recognise the same skill in a CV and a job, for example “ReactJS” and “React”.</p>
      <Input type="search" aria-label="Search skills" placeholder="Search" className="mb-4 max-w-xs" value={search} onChange={(e) => setSearch(e.target.value)} />
      {!data ? <Skeleton className="h-96" /> : rows.length === 0 ? <Card className="text-center text-muted-foreground">No skill matches your search.</Card> : (
        <div className="relative overflow-x-auto rounded-xl border bg-card" tabIndex={0} role="region" aria-label="Skills table">
          <table className="w-full min-w-xl text-left">
            <thead className="border-b text-sm"><tr><th className="px-5 py-3 font-medium">Skill</th><th className="font-medium">Area</th><th className="font-medium">Other names</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody className="divide-y">
              {rows.map(([key, s]) => (
                <tr key={key}>
                  <th scope="row" className="px-5 py-2 font-medium">{s.display}</th>
                  <td className="pr-4">{capitalise(s.domain)}</td>
                  <td className="pr-4 text-muted-foreground">{s.aliases.join(", ") || "–"}</td>
                  <td className="pr-3 text-right whitespace-nowrap">
                    <Button variant="ghost" size="icon" aria-label={`Edit ${s.display}`} onClick={() => setEditing({ id: key, entry: s })}><Pencil aria-hidden /></Button>
                    <Button variant="ghost" size="icon" aria-label={`Delete ${s.display}`} disabled={erase.isPending} onClick={() => erase.mutate(key)}><Trash2 aria-hidden /></Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && <SkillForm {...editing} existing={data ?? {}} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); toast.success("Skill saved"); refresh(); }} />}
    </>
  );
}

interface SkillFormProps {
  /** null for a new skill */
  id: string | null;
  entry: TaxonomyEntry;
  existing: Record<string, TaxonomyEntry>;
  onClose: () => void;
  onSaved: () => void;
}
function SkillForm({ id, entry, existing, onClose, onSaved }: SkillFormProps) {
  const [display, setDisplay] = useState(entry.display);
  const [domain, setDomain] = useState(entry.domain);
  const [aliases, setAliases] = useState(entry.aliases.join(", "));
  const key = id ?? skillKey(display);
  const clash = id === null && key in existing;
  const save = useMutation({
    mutationFn: () => adminApi.saveSkill(key, { display: display.trim(), domain: domain.trim().toLowerCase(), aliases: aliases.split(",").map((a) => a.trim()).filter(Boolean) }),
    onSuccess: onSaved,
  });
  return (
    <FormDialog title={id ? `Edit ${entry.display}` : "Add a skill"} onClose={onClose}>
      <form className="mt-4 space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <Field id="s-name" label="Name"><Input id="s-name" value={display} maxLength={60} onChange={(e) => setDisplay(e.target.value)} /></Field>
        <Field id="s-area" label="Area"><Input id="s-area" list="areas" value={domain} maxLength={40} onChange={(e) => setDomain(e.target.value)} /></Field>
        <datalist id="areas">{[...new Set(Object.values(existing).map((s) => s.domain))].map((d) => <option key={d} value={d} />)}</datalist>
        <Field id="s-alias" label="Other names" help="Separate them with commas."><Input id="s-alias" value={aliases} onChange={(e) => setAliases(e.target.value)} /></Field>
        <p role="alert" className="min-h-6 text-destructive">{clash ? "This skill already exists." : save.error && errorMessage(save.error)}</p>
        <div className="flex justify-end gap-3"><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" busy={save.isPending} disabled={!key || !domain.trim() || clash}>Save skill</Button></div>
      </form>
    </FormDialog>
  );
}
