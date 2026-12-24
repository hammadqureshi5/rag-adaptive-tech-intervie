import { useMutation } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { candidateApi, type InterviewState } from "@/api/candidate";
import { Button } from "@/components/ui/button";
import { Card, Input } from "@/components/ui/primitives";
import { hideWords, splitTags } from "@/lib/redaction";
import { errorMessage } from "@/lib/utils";

const MAX_WORDS = 20;

export function ReviewScreen({ token, state, onDone }: { token: string; state: InterviewState; onDone: () => void }) {
  const original = state.redacted_cv ?? "";
  const [words, setWords] = useState<string[]>([]);
  const [entry, setEntry] = useState("");
  const [note, setNote] = useState("");
  const text = useMemo(() => hideWords(original, words), [original, words]);
  const confirm = useMutation({ mutationFn: () => candidateApi.confirm(token, words), onSuccess: onDone });

  const add = (event: FormEvent) => {
    event.preventDefault();
    const word = entry.trim();
    if (word.length < 2) return setNote("Enter at least two characters.");
    if (words.length >= MAX_WORDS) return setNote(`You can hide up to ${MAX_WORDS} words or phrases.`);
    if (hideWords(text, [word]) === text) return setNote(`"${word}" does not appear in the text.`);
    setWords([...words, word]);
    setEntry("");
    setNote(`"${word}" is now hidden.`);
  };

  return (
    <Card>
      <h1 className="text-2xl font-semibold">Check what we will use</h1>
      <p className="mt-2 max-w-prose">
        This is your CV with personal details replaced by tags. Nothing has been sent to the AI model yet. If something
        personal is still visible, hide it below.
      </p>
      <div
        tabIndex={0}
        role="region"
        aria-label="Your CV after removing personal details"
        className="mt-6 h-80 overflow-y-auto rounded-lg border bg-background p-4 text-sm whitespace-pre-wrap"
      >
        {splitTags(text).map((part, i) =>
          part.isTag ? (
            <mark key={i} className="rounded bg-accent px-1 font-medium text-accent-foreground">{part.text}</mark>
          ) : (
            part.text
          ),
        )}
      </div>

      <form onSubmit={add} className="mt-6">
        <label htmlFor="hide" className="font-medium">Hide a word or phrase</label>
        <div className="mt-2 flex gap-3">
          <Input id="hide" value={entry} onChange={(e) => setEntry(e.target.value)} maxLength={100} autoComplete="off"
                 aria-describedby="hide-note" />
          <Button type="submit" variant="outline">Hide</Button>
        </div>
        <p id="hide-note" role="status" className="mt-2 min-h-6 text-sm text-muted-foreground">{note}</p>
      </form>
      {words.length > 0 && (
        <ul className="mt-1 flex flex-wrap gap-2" aria-label="Hidden words">
          {words.map((word) => (
            <li key={word} className="flex items-center gap-1 rounded-md bg-muted py-1 pr-1 pl-3 text-sm">
              {word}
              <button type="button" className="cursor-pointer rounded p-1 hover:bg-border" aria-label={`Show "${word}" again`}
                      onClick={() => setWords(words.filter((w) => w !== word))}>
                <X className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <p role="alert" className="mt-4 min-h-6 text-destructive">
        {confirm.error ? errorMessage(confirm.error) : state.error}
      </p>
      <Button className="mt-2" onClick={() => confirm.mutate()} busy={confirm.isPending || confirm.isSuccess}>
        {state.error ? "Try again" : "This looks right, continue"}
      </Button>
    </Card>
  );
}
