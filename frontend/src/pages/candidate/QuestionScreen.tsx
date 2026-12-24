import { useMutation } from "@tanstack/react-query";
import { Clock, Code } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { candidateApi, type Question } from "@/api/candidate";
import { ApiError } from "@/api/client";
import { RichText } from "@/components/RichText";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Card, Progress, Textarea } from "@/components/ui/primitives";
import { useCountdown } from "@/hooks/useCountdown";
import { useDraft, type SaveStatus } from "@/hooks/useDraft";
import { cn, errorMessage, formatClock } from "@/lib/utils";

export const WARNING_S = 30;
const MAX_CHARACTERS = 20000;
const SAVE_TEXT: Record<SaveStatus, string> = {
  idle: "",
  unsaved: "Saving soon",
  saved: "Saved",
  offline: "Not saved online yet. Your text is kept in this tab.",
};

interface QuestionScreenProps {
  token: string;
  question: Question;
  /** Changes whenever the server sends a fresh `remaining_s`. */
  receivedAt: number;
  onAnswered: () => void;
  /** The question was already answered elsewhere, so the page should reload its state. */
  onStale: () => void;
}

export function QuestionScreen({ token, question, receivedAt, onAnswered, onStale }: QuestionScreenProps) {
  const [deadline, setDeadline] = useState(() => performance.now() + question.remaining_s * 1000);
  useEffect(() => {
    setDeadline(performance.now() + question.remaining_s * 1000);
  }, [receivedAt, question.remaining_s]);
  const seconds = useCountdown(deadline);
  const draft = useDraft(token, question.id, question.draft);
  const [codeFont, setCodeFont] = useState(false);
  const [dialog, setDialog] = useState<"none" | "time-up" | "empty">("none");
  const box = useRef<HTMLTextAreaElement>(null);
  const sending = useRef(false);
  const timeUp = seconds <= 0;
  const warned = seconds <= WARNING_S;

  const submit = useMutation({
    mutationFn: () => {
      draft.setClosed(true);
      return candidateApi.answer(token, question.id, draft.text);
    },
    onSuccess: ({ score }) => {
      draft.clear();
      if (score !== undefined) toast.success(`Score: ${Math.round(score * 100)}%`);
      onAnswered();
    },
    onError: (error) => {
      sending.current = false;
      draft.setClosed(false);
      toast.error(errorMessage(error));
      if (error instanceof ApiError && error.status === 409) onStale();
    },
  });

  useEffect(() => box.current?.focus(), []);
  useEffect(() => {
    if (timeUp) setDialog((d) => (d === "none" ? "time-up" : d));
  }, [timeUp]);

  const send = () => {
    setDialog("none");
    if (sending.current) return; // a double click arrives before `isPending` re-renders
    sending.current = true;
    submit.mutate();
  };
  const requestSubmit = () => (draft.text.trim() ? send() : setDialog("empty"));

  const insertCodeBlock = () => {
    const el = box.current!;
    const { selectionStart: from, selectionEnd: to, value } = el;
    const before = value.slice(0, from);
    const lead = before && !before.endsWith("\n") ? "\n" : "";
    const start = from + lead.length + 4;
    const next = `${before}${lead}\`\`\`\n${value.slice(from, to)}\n\`\`\`\n${value.slice(to)}`;
    if (next.length > MAX_CHARACTERS) return;
    draft.setText(next);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start, start + (to - from));
    });
  };

  return (
    <div>
      <div className="flex h-10 items-center justify-between gap-4">
        <p className="font-medium">Question {question.number} of {question.total}</p>
        <p
          className={cn("flex items-center gap-2 rounded-md px-3 py-1.5 tabular-nums", warned && "bg-warning font-medium text-warning-foreground")}
          role="timer"
          aria-label={timeUp ? "Time is up" : `Time left ${formatClock(seconds)}`}
        >
          <Clock className="size-4" aria-hidden /> {timeUp ? "Time is up" : formatClock(seconds)}
        </p>
      </div>
      <p role="status" className="sr-only">{warned && !timeUp && "About 30 seconds left for this question."}</p>
      <Progress className="mt-3" value={((question.number - 1) / question.total) * 100}
                aria-label={`${question.number - 1} of ${question.total} questions answered`} />

      <Card className="mt-6">
        {question.skill && (
          <p className="inline-block rounded-md bg-accent px-2.5 py-1 text-sm font-medium text-accent-foreground">{question.skill}</p>
        )}
        <h1 id="question" className="mt-4 text-xl font-semibold"><RichText text={question.text} /></h1>

        <div className="mt-6 flex flex-wrap items-center justify-between gap-2">
          <label htmlFor="answer" className="font-medium">Your answer</label>
          <div className="flex gap-2">
            <Button variant="ghost" size="sm" onClick={insertCodeBlock}><Code aria-hidden /> Insert code block</Button>
            <Button variant="outline" size="sm" aria-pressed={codeFont} onClick={() => setCodeFont(!codeFont)}
                    className={cn("font-mono", codeFont && "bg-accent text-accent-foreground hover:bg-accent")}>
              Code font
            </Button>
          </div>
        </div>
        <Textarea
          id="answer"
          ref={box}
          aria-describedby="question"
          value={draft.text}
          onChange={(e) => draft.setText(e.target.value)}
          maxLength={MAX_CHARACTERS}
          disabled={submit.isPending}
          spellCheck={!codeFont}
          className={cn("mt-2 min-h-64 resize-y", codeFont && "font-mono text-sm")}
        />
        <div className="mt-2 flex min-h-6 justify-between gap-4 text-sm text-muted-foreground">
          <span role="status">{SAVE_TEXT[draft.status]}</span>
          <span className="shrink-0 tabular-nums">
            {draft.text.length.toLocaleString("en")}{draft.text.length > MAX_CHARACTERS * 0.9 && ` of ${MAX_CHARACTERS.toLocaleString("en")}`} characters
          </span>
        </div>
        <div className="mt-4 flex justify-end">
          <Button onClick={requestSubmit} busy={submit.isPending}>Submit answer</Button>
        </div>
      </Card>

      <ConfirmDialog
        open={dialog === "time-up"}
        onOpenChange={(open) => !open && setDialog("none")}
        title="Time is up for this question"
        actions={
          <>
            <Button variant="outline" onClick={() => setDialog("none")}>Keep writing</Button>
            <Button onClick={send}>Submit answer</Button>
          </>
        }
      >
        {draft.text.trim()
          ? "Submit what you have written, or finish your thought first. Answers submitted from now on are marked as late."
          : "You have not written anything yet. You can still answer, but it will be marked as late."}
      </ConfirmDialog>
      <ConfirmDialog
        open={dialog === "empty"}
        onOpenChange={(open) => !open && setDialog("none")}
        title="Submit without an answer?"
        actions={
          <>
            <Button variant="outline" onClick={() => setDialog("none")}>Go back</Button>
            <Button onClick={send}>Skip question</Button>
          </>
        }
      >
        An empty answer scores zero. Even a short or partial answer can earn something.
      </ConfirmDialog>
    </div>
  );
}
