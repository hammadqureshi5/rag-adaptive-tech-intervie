import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CloudOff, FileWarning, Link2Off, Loader2, WifiOff } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { toast } from "sonner";
import { candidateApi, type InterviewState } from "@/api/candidate";
import { ApiError } from "@/api/client";
import { Shell } from "@/components/Shell";
import { StatusMessage } from "@/components/StatusMessage";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Card, Skeleton } from "@/components/ui/primitives";
import { cn, errorMessage } from "@/lib/utils";
import { FinishScreen } from "./FinishScreen";
import { QuestionScreen } from "./QuestionScreen";
import { ReviewScreen } from "./ReviewScreen";

/** True while the server is working and the page should keep asking. */
const isWaiting = (s: InterviewState) =>
  s.status === "processing" || s.status === "reporting" || (s.status === "interviewing" && !s.question);

export function InterviewPage() {
  const { token = "" } = useParams();
  const queryClient = useQueryClient();
  const queryKey = ["interview", token];
  const { data: state, error, refetch, isFetching, dataUpdatedAt } = useQuery({
    queryKey,
    queryFn: () => candidateApi.state(token),
    refetchInterval: (q) => (q.state.error ? 3000 : q.state.data && isWaiting(q.state.data) ? 1000 : false),
    refetchOnWindowFocus: false,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey });
  const onError = (e: unknown) => {
    toast.error(errorMessage(e));
    void refresh();
  };
  const start = useMutation({ mutationFn: () => candidateApi.start(token), onSuccess: refresh, onError });
  const end = useMutation({ mutationFn: () => candidateApi.end(token), onSuccess: refresh, onError });
  const [confirmEnd, setConfirmEnd] = useState(false);

  useEffect(() => {
    if (state) document.title = `${state.job_title} interview`;
  }, [state]);

  if (!state)
    return (
      <Shell>
        {!error ? (
          <Card aria-busy="true" aria-label="Loading">
            <Skeleton className="h-8 w-1/2" />
            <Skeleton className="mt-6 h-48" />
          </Card>
        ) : error instanceof ApiError && error.status === 404 ? (
          <StatusMessage icon={Link2Off} title="This interview was not found">
            The link may be incomplete, or the interview may have been deleted.
          </StatusMessage>
        ) : (
          <StatusMessage
            icon={CloudOff}
            title="We could not load your interview"
            action={<Button onClick={() => refetch()} busy={isFetching}>Try again</Button>}
          >
            {errorMessage(error)} Your progress is saved.
          </StatusMessage>
        )}
      </Shell>
    );

  const interviewing = state.status === "interviewing";
  return (
    <Shell
      title={state.job_title}
      actions={
        interviewing && state.question && (
          <Button variant="ghost" size="sm" onClick={() => setConfirmEnd(true)}>End interview</Button>
        )
      }
    >
      {error && (
        <p role="status" className="mb-4 flex items-center gap-2 rounded-lg bg-warning px-4 py-3 text-warning-foreground">
          <WifiOff className="size-4 shrink-0" aria-hidden /> Connection lost. Trying to reconnect; your work is kept here.
        </p>
      )}
      {state.status === "processing" && <Preparing step={state.step} />}
      {state.status === "review" && <ReviewScreen token={token} state={state} onDone={refresh} />}
      {state.status === "ready" && (
        <Card>
          <h1 className="text-2xl font-semibold">Your interview is ready</h1>
          <ul className="mt-4 max-w-prose list-disc space-y-1.5 pl-5">
            <li>There will be up to {state.max_questions} questions, shown one at a time. You cannot go back.</li>
            <li>The timer starts when a question appears. If you need longer you can still submit, but the answer is marked as late.</li>
            <li>Write full sentences where you can. Code is welcome.</li>
            <li>Your writing is saved as you type. If the page closes, open this same address to continue. The timer keeps running.</li>
          </ul>
          <Button className="mt-6" onClick={() => start.mutate()} busy={start.isPending}>Start interview</Button>
        </Card>
      )}
      {interviewing && !state.question && <NextQuestionLoading />}
      {interviewing && state.question && (
        <QuestionScreen
          key={state.question.id}
          token={token}
          question={state.question}
          receivedAt={dataUpdatedAt}
          onAnswered={() => {
            queryClient.setQueryData<InterviewState>(queryKey, (old) => old && { ...old, question: null });
            void refresh();
          }}
          onStale={refresh}
        />
      )}
      {state.status === "reporting" && (
        <Card className="flex items-center gap-4" role="status">
          <Loader2 className="size-6 animate-spin text-primary" aria-hidden />
          <p className="text-lg font-medium">Finishing your interview</p>
        </Card>
      )}
      {state.status === "completed" && <FinishScreen token={token} state={state} onSurveyed={refresh} />}
      {state.status === "failed" && (
        <StatusMessage
          icon={FileWarning}
          title="We could not continue"
          action={<Button asChild><Link to={`/apply/${state.apply_link}`}>Upload a CV again</Link></Button>}
        >
          {state.error}
        </StatusMessage>
      )}
      <ConfirmDialog
        open={confirmEnd}
        onOpenChange={setConfirmEnd}
        title="End the interview now?"
        actions={
          <>
            <Button variant="outline" onClick={() => setConfirmEnd(false)}>Keep going</Button>
            <Button
              variant="destructive"
              onClick={() => {
                setConfirmEnd(false);
                end.mutate();
              }}
            >
              End interview
            </Button>
          </>
        }
      >
        The answers you have submitted are kept. The question on screen will not be submitted, and you cannot come back.
      </ConfirmDialog>
    </Shell>
  );
}

const STEPS = [
  { keys: ["reading"], label: "Reading your CV" },
  { keys: ["anonymising"], label: "Removing personal details" },
  { keys: ["finding_skills"], label: "Finding your skills" },
  { keys: ["planning"], label: "Preparing your interview" },
];

function Preparing({ step }: { step: string }) {
  const current = Math.max(0, STEPS.findIndex((s) => s.keys.includes(step)));
  return (
    <Card>
      <h1 className="text-2xl font-semibold">Getting things ready</h1>
      <p className="mt-2 text-muted-foreground">This can take a minute or two. You can leave this page open.</p>
      <p role="status" className="sr-only">{STEPS[current]!.label}</p>
      <ol className="mt-6 space-y-4">
        {STEPS.map(({ label }, i) => (
          <li key={label} aria-current={i === current ? "step" : undefined}
              className={cn("flex items-center gap-3", i > current && "text-muted-foreground", i === current && "font-medium")}>
            <span className={cn("flex size-7 items-center justify-center rounded-full border", i <= current && "border-primary text-primary")}>
              {i < current ? <Check className="size-4" aria-hidden />
                : i === current ? <Loader2 className="size-4 animate-spin" aria-hidden />
                : <span className="size-1.5 rounded-full bg-muted-foreground" />}
            </span>
            {label}
            {i < current && <span className="sr-only">(done)</span>}
          </li>
        ))}
      </ol>
    </Card>
  );
}

/** Same outline as the question screen, so nothing jumps when the question arrives. */
function NextQuestionLoading() {
  return (
    <div aria-busy="true">
      <p role="status" className="flex h-10 items-center gap-2 text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden /> Preparing your next question
      </p>
      <Skeleton className="mt-3 h-1.5 w-full rounded-full" />
      <Card className="mt-6">
        <Skeleton className="h-6 w-24" />
        <Skeleton className="mt-4 h-7 w-11/12" />
        <Skeleton className="mt-2 h-7 w-2/3" />
        <Skeleton className="mt-6 h-72" />
      </Card>
    </div>
  );
}
