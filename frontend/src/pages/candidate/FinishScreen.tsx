import { useMutation } from "@tanstack/react-query";
import { CircleCheck } from "lucide-react";
import { useState } from "react";
import { candidateApi, type InterviewState, type SurveyKey } from "@/api/candidate";
import { Button } from "@/components/ui/button";
import { Card, Textarea } from "@/components/ui/primitives";
import { errorMessage } from "@/lib/utils";

export function FinishScreen({ token, state, onSurveyed }: { token: string; state: InterviewState; onSurveyed: () => void }) {
  return (
    <div className="space-y-6">
      <Card>
        <CircleCheck className="size-8 text-primary" aria-hidden />
        <h1 className="mt-4 text-2xl font-semibold">Thank you, your interview is complete</h1>
        <p className="mt-2 max-w-prose text-muted-foreground">
          Your answers have been saved. The person who sent you the link can now see your results. You can close this page.
        </p>
        {state.fit_score != null && <p className="mt-4 text-lg font-medium">Overall score: {Math.round(state.fit_score)} out of 100</p>}
      </Card>
      {state.feedback && (
        <Card>
          <h2 className="text-xl font-semibold">Feedback</h2>
          <p className="mt-2 max-w-prose">{state.feedback.summary}</p>
          {state.feedback.items.map((item) => (
            <div key={item.skill} className="mt-4 max-w-prose">
              <h3 className="font-semibold">{item.skill}</h3>
              <p>{item.feedback}</p>
            </div>
          ))}
        </Card>
      )}
      {state.survey === "open" && <Survey token={token} onDone={onSurveyed} />}
      {state.survey === "done" && (
        <Card role="status"><p className="font-medium">Thank you for answering the survey.</p></Card>
      )}
    </div>
  );
}

const ITEMS: { key: SurveyKey; text: string }[] = [
  { key: "job_relevance", text: "The questions were relevant to the job." },
  { key: "cv_relevance", text: "The questions fitted my own experience." },
  { key: "clarity", text: "The questions were clear." },
  { key: "difficulty", text: "The difficulty suited my level." },
  { key: "fairness", text: "The interview felt fair." },
];
const SCALE = ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"];

function Survey({ token, onDone }: { token: string; onDone: () => void }) {
  const [ratings, setRatings] = useState<Partial<Record<SurveyKey, number>>>({});
  const [comment, setComment] = useState("");
  const send = useMutation({ mutationFn: () => candidateApi.survey(token, ratings, comment), onSuccess: onDone });
  const none = Object.keys(ratings).length === 0;
  return (
    <Card>
      <h2 className="text-xl font-semibold">How was it? (optional)</h2>
      <p className="mt-2 max-w-prose text-muted-foreground">
        Your answers are used for research. They do not change your results and are not shown with them.
      </p>
      <form
        className="mt-6 space-y-6"
        onSubmit={(e) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        {ITEMS.map(({ key, text }) => (
          <fieldset key={key}>
            <legend className="font-medium">{text}</legend>
            <div className="mt-2 grid gap-2 sm:grid-cols-5">
              {SCALE.map((label, i) => (
                <label
                  key={label}
                  className="flex min-h-11 cursor-pointer items-center gap-3 rounded-md border border-input px-3 py-2 text-sm has-checked:border-primary has-checked:bg-accent has-checked:text-accent-foreground has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring sm:justify-center sm:px-2 sm:text-center"
                >
                  <input type="radio" name={key} value={i + 1} checked={ratings[key] === i + 1} className="accent-primary sm:sr-only"
                         onChange={() => setRatings({ ...ratings, [key]: i + 1 })} />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        <div>
          <label htmlFor="comment" className="font-medium">Anything else? Please leave out personal details.</label>
          <Textarea id="comment" className="mt-2 min-h-24" maxLength={2000} value={comment} onChange={(e) => setComment(e.target.value)} />
        </div>
        <p role="alert" className="min-h-6 text-destructive">{send.error && errorMessage(send.error)}</p>
        <Button type="submit" disabled={none} busy={send.isPending}>Send survey</Button>
      </form>
    </Card>
  );
}
