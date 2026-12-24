import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router";
import { toast } from "sonner";
import { researchApi, type Rating, type RatingItem } from "@/api/admin";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";
import { Card, Checkbox, Field, Input, Progress, Skeleton, Textarea } from "@/components/ui/primitives";
import { errorMessage } from "@/lib/utils";
import { LoadError, PageTitle } from "@/pages/recruiter/RecruiterApp";

const AGREE = ["1 Very poor", "2 Poor", "3 Acceptable", "4 Good", "5 Very good"];
const SCALES: { key: "correctness" | "relevance" | "clarity" | "difficulty"; label: string; options: string[] }[] = [
  { key: "correctness", label: "Are the reference answer and key points correct?", options: AGREE },
  { key: "relevance", label: "Does the question fit this job and CV?", options: AGREE },
  { key: "clarity", label: "Is the question clear?", options: AGREE },
  { key: "difficulty", label: "Who is this question suited to?", options: ["Beginner", "Intermediate", "Advanced"] },
];

export function RatingPage() {
  const { id = "" } = useParams();
  const [name, setName] = useState("");
  const [rater, setRater] = useState("");
  const back = { to: "/recruiter/research", label: "Research" };
  if (rater) return <><PageTitle back={back} title="Rate questions" /><Rate setId={id} rater={rater} /></>;
  return (
    <>
      <PageTitle back={back} title="Rate questions" />
      <Card className="max-w-xl">
        <form onSubmit={(e) => { e.preventDefault(); setRater(name.trim()); }}>
          <Field id="rater" label="Your rater code" help="Use a code such as R1, not your name. Use the same code to continue later."><Input id="rater" value={name} maxLength={40} onChange={(e) => setName(e.target.value)} /></Field>
          <p className="mt-4 text-muted-foreground">You will see questions in random order. How each one was made is hidden on purpose, so please judge only what you see.</p>
          <Button type="submit" className="mt-5" disabled={!name.trim()}>Start rating</Button>
        </form>
      </Card>
    </>
  );
}

function Rate({ setId, rater }: { setId: string; rater: string }) {
  const { data: items, error, refetch } = useQuery({ queryKey: ["rating-items", setId, rater], queryFn: () => researchApi.ratingItems(setId, rater), staleTime: Infinity });
  const [index, setIndex] = useState<number | null>(null);
  if (error) return <LoadError error={error} what="set" onRetry={refetch} />;
  if (!items) return <Skeleton className="h-96" />;
  const done = items.filter((i) => i.rating).length;
  const firstOpen = items.findIndex((i) => !i.rating);
  const current = index ?? (firstOpen === -1 ? items.length : firstOpen);
  const item = items[current];
  return (
    <>
      <div className="mb-6">
        <p className="mb-2 font-medium">{done} of {items.length} rated</p>
        <Progress value={(done / items.length) * 100} aria-label={`${done} of ${items.length} rated`} />
      </div>
      {item ? (
        <RateItem key={item.item_id} setId={setId} rater={rater} item={item} position={`Question ${current + 1} of ${items.length}`} onPrevious={current > 0 ? () => setIndex(current - 1) : undefined} onNext={() => setIndex(current + 1)} />
      ) : (
        <Card><h2 className="text-xl font-semibold">{done === items.length ? "All questions are rated. Thank you." : "You have reached the end."}</h2>
          <div className="mt-4 flex gap-3">{firstOpen !== -1 && <Button onClick={() => setIndex(firstOpen)}>Go to the first unrated question</Button>}<Button variant="outline" onClick={() => setIndex(0)}>Look through them again</Button></div></Card>
      )}
    </>
  );
}

interface RateItemProps {
  setId: string;
  rater: string;
  item: RatingItem;
  position: string;
  onPrevious?: () => void;
  onNext: () => void;
}

function RateItem({ setId, rater, item, position, onPrevious, onNext }: RateItemProps) {
  const queryClient = useQueryClient();
  const [r, setR] = useState<Partial<Rating>>(item.rating ?? { factual_error: false, comment: "" });
  const save = useMutation({
    mutationFn: () => researchApi.saveRating(setId, item.item_id, rater, r as Rating),
    onSuccess: () => {
      queryClient.setQueryData<RatingItem[]>(["rating-items", setId, rater], (all) => all?.map((i) => (i.item_id === item.item_id ? { ...i, rating: r as Rating } : i)));
      void queryClient.invalidateQueries({ queryKey: ["rating-sets"] });
      window.scrollTo({ top: 0 });
      onNext();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const complete = SCALES.every((s) => r[s.key] !== undefined);
  return (
    <div className="grid items-start gap-6 lg:grid-cols-2">
      <Card>
        <p className="text-sm text-muted-foreground">{position}</p>
        <h2 className="mt-1 text-xl font-semibold"><RichText text={item.question} /></h2>
        <h3 className="mt-6 font-medium">Reference answer</h3><p className="mt-1">{item.reference_answer}</p>
        <h3 className="mt-5 font-medium">Key points</h3><ul className="mt-1 list-disc space-y-1 pl-5">{item.key_points.map((k, i) => <li key={i}>{k}</li>)}</ul>
        <dl className="mt-6 space-y-3 rounded-lg bg-muted p-4 text-sm">
          <div><dt className="font-medium">Job</dt><dd>{item.job_title}: {item.job_context || item.skill}</dd></div>
          <div><dt className="font-medium">CV says about {item.skill}</dt><dd>{item.cv_evidence || "Nothing"}</dd></div>
        </dl>
      </Card>
      <Card>
        <form className="space-y-6" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          {SCALES.map(({ key, label, options }) => (
            <fieldset key={key}>
              <legend className="font-medium">{label}</legend>
              <div className="mt-2 flex flex-wrap gap-2">
                {options.map((o, i) => (
                  <label key={o} className="cursor-pointer rounded-md border border-input px-3 py-2 text-sm has-checked:border-primary has-checked:bg-accent has-checked:text-accent-foreground has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring">
                    <input type="radio" className="sr-only" name={key} checked={r[key] === i + 1} onChange={() => setR({ ...r, [key]: i + 1 })} />{o}
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
          <div className="flex gap-3"><Checkbox id="error" checked={r.factual_error === true} onCheckedChange={(v) => setR({ ...r, factual_error: v === true })} /><label htmlFor="error" className="cursor-pointer">Something here is factually wrong</label></div>
          <Field id="rate-comment" label="Comment (optional)"><Textarea id="rate-comment" className="min-h-20" maxLength={2000} value={r.comment ?? ""} onChange={(e) => setR({ ...r, comment: e.target.value })} /></Field>
          <div className="flex flex-wrap justify-between gap-3">
            <Button variant="ghost" disabled={!onPrevious} onClick={onPrevious}>Previous</Button>
            <div className="flex gap-3"><Button variant="outline" onClick={onNext}>Skip</Button><Button type="submit" disabled={!complete} busy={save.isPending}>Save and continue</Button></div>
          </div>
        </form>
      </Card>
    </div>
  );
}
