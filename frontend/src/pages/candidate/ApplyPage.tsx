import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, CloudOff, FileText, Link2Off, Lock, Upload } from "lucide-react";
import { useEffect, useId, useRef, useState, type DragEvent, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router";
import { candidateApi, type JobWelcome } from "@/api/candidate";
import { ApiError } from "@/api/client";
import { Shell } from "@/components/Shell";
import { StatusMessage } from "@/components/StatusMessage";
import { Button } from "@/components/ui/button";
import { Card, Checkbox, Skeleton } from "@/components/ui/primitives";
import { cn, errorMessage, formatMinutes } from "@/lib/utils";

export function ApplyPage() {
  const { link = "" } = useParams();
  const { data: job, error, refetch, isFetching } = useQuery({
    queryKey: ["welcome", link],
    queryFn: () => candidateApi.welcome(link),
    staleTime: Infinity,
  });
  const [consent, setConsent] = useState(false);
  const [storeCv, setStoreCv] = useState(false);
  const [step, setStep] = useState<"welcome" | "upload">("welcome");

  useEffect(() => {
    document.title = job ? `${job.title} interview` : "Technical interview";
  }, [job]);

  if (error)
    return (
      <Shell>
        {error instanceof ApiError && error.status === 404 ? (
          <StatusMessage icon={Link2Off} title="This link is not valid">
            Check that you copied the whole link, or ask the person who sent it for a new one.
          </StatusMessage>
        ) : (
          <StatusMessage
            icon={CloudOff}
            title="We could not load this interview"
            action={<Button onClick={() => refetch()} busy={isFetching}>Try again</Button>}
          >
            {errorMessage(error)}
          </StatusMessage>
        )}
      </Shell>
    );
  if (!job)
    return (
      <Shell>
        <Card aria-busy="true" aria-label="Loading">
          <Skeleton className="h-9 w-2/3" />
          <Skeleton className="mt-6 h-28" />
          <Skeleton className="mt-6 h-40" />
        </Card>
      </Shell>
    );
  if (!job.open)
    return (
      <Shell title={job.title}>
        <StatusMessage
          icon={Lock}
          title="This interview is not open yet"
          action={<Button onClick={() => refetch()} busy={isFetching}>Check again</Button>}
        >
          It is still being set up. Try again in a few minutes.
        </StatusMessage>
      </Shell>
    );
  return (
    <Shell title={job.title}>
      {step === "welcome" ? (
        <Welcome
          job={job}
          consent={consent}
          onConsent={setConsent}
          storeCv={storeCv}
          onStoreCv={setStoreCv}
          onContinue={() => setStep("upload")}
        />
      ) : (
        <UploadCv link={link} maxMb={job.max_upload_mb} storeCv={storeCv} onBack={() => setStep("welcome")} />
      )}
    </Shell>
  );
}

function Fact({ value, children }: { value: string; children: ReactNode }) {
  return (
    <div className="flex-1 sm:not-first:border-l sm:not-first:pl-6">
      <dt className="text-sm text-muted-foreground">{children}</dt>
      <dd className="text-lg font-semibold">{value}</dd>
    </div>
  );
}

interface WelcomeProps {
  job: JobWelcome;
  consent: boolean;
  onConsent: (value: boolean) => void;
  storeCv: boolean;
  onStoreCv: (value: boolean) => void;
  onContinue: () => void;
}

function Welcome({ job, consent, onConsent, storeCv, onStoreCv, onContinue }: WelcomeProps) {
  const consentId = useId();
  const storeId = useId();
  const [missing, setMissing] = useState(false);
  return (
    <Card>
      <h1 className="text-3xl font-semibold">{job.title}</h1>
      <p className="mt-3 max-w-prose">
        This is a written technical interview. You upload your CV, then answer questions chosen for this job and your
        experience. The difficulty adapts as you go.
      </p>
      <dl className="mt-6 flex flex-col gap-4 rounded-lg bg-muted p-5 sm:flex-row sm:gap-6">
        <Fact value={`Up to ${job.max_questions}`}>Questions</Fact>
        <Fact value={formatMinutes(job.question_time_limit_s)}>Suggested time for each</Fact>
        <Fact value={`${formatMinutes(job.session_time_limit_s)} at most`}>Total answering time</Fact>
      </dl>

      <h2 className="mt-8 text-lg font-semibold">How your information is used</h2>
      <ul className="mt-2 max-w-prose list-disc space-y-1.5 pl-5">
        <li>
          Your name, contact details and similar personal information are removed from your CV automatically. This can
          miss things, so you check the result before it is used.
        </li>
        <li>
          {job.llm_is_external
            ? "The checked CV text is then sent to an external AI service, which finds your skills and helps write questions. Your answers are not sent to it."
            : "An AI model then uses the checked CV text to find your skills and help write questions. It does not see your answers."}
        </li>
        <li>
          Your answers are scored automatically by comparing their meaning with reference answers. The person who sent
          you this link can see your answers and results.
        </li>
        <li>The checked CV text and your answers are stored. You can ask the person who sent you this link to delete them.</li>
      </ul>

      <div className="mt-8 space-y-4 border-t pt-6">
        <div className="flex gap-3">
          <Checkbox
            id={consentId}
            checked={consent}
            onCheckedChange={(v) => {
              onConsent(v === true);
              setMissing(false);
            }}
            aria-required
            aria-invalid={missing}
            aria-describedby={missing ? `${consentId}-error` : undefined}
          />
          <label htmlFor={consentId} className="cursor-pointer">
            I have read how my information is used and I agree to take part.
          </label>
        </div>
        {job.stores_raw_cv && (
          <div className="flex gap-3">
            <Checkbox id={storeId} checked={storeCv} onCheckedChange={(v) => onStoreCv(v === true)} />
            <label htmlFor={storeId} className="cursor-pointer">
              Optional: you may also keep an encrypted copy of my original CV.
            </label>
          </div>
        )}
        <p id={`${consentId}-error`} role="alert" className="min-h-6 text-destructive">
          {missing && "Tick the box above to continue."}
        </p>
        <Button onClick={() => (consent ? onContinue() : setMissing(true))}>Continue to CV upload</Button>
      </div>
    </Card>
  );
}

export function validateCv(file: File, maxMb: number): string | null {
  if (!/\.(pdf|docx)$/i.test(file.name)) return "Choose a PDF or DOCX file.";
  if (file.size === 0) return "This file is empty.";
  if (file.size > maxMb * 1024 * 1024) return `This file is larger than ${maxMb} MB.`;
  return null;
}

function UploadCv({ link, maxMb, storeCv, onBack }: { link: string; maxMb: number; storeCv: boolean; onBack: () => void }) {
  const navigate = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const upload = useMutation({
    mutationFn: (chosen: File) => candidateApi.apply(link, chosen, storeCv),
    onSuccess: ({ token }) => navigate(`/interview/${token}`, { replace: true }),
    onError: (error) => setProblem(errorMessage(error)),
  });

  const choose = (chosen: File | undefined) => {
    if (!chosen) return;
    const issue = validateCv(chosen, maxMb);
    setProblem(issue);
    setFile(issue ? null : chosen);
  };
  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setOver(false);
    if (!upload.isPending) choose(event.dataTransfer.files[0]);
  };

  return (
    <Card>
      <h1 className="text-2xl font-semibold">Upload your CV</h1>
      <p className="mt-2 text-muted-foreground">PDF or DOCX, up to {maxMb} MB. Scanned images cannot be read.</p>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
        className={cn(
          "mt-6 flex min-h-52 flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed border-input p-6 text-center transition-colors",
          over && "border-primary bg-accent",
        )}
      >
        {file ? <FileText className="size-8 text-primary" aria-hidden /> : <Upload className="size-8 text-primary" aria-hidden />}
        <p className="max-w-full font-medium break-words">{file ? file.name : "Drag your CV here"}</p>
        <Button variant="outline" size="sm" onClick={() => input.current?.click()} disabled={upload.isPending}>
          {file ? "Choose a different file" : "Choose a file"}
        </Button>
        <input
          ref={input}
          type="file"
          accept=".pdf,.docx"
          className="sr-only"
          tabIndex={-1}
          aria-label="CV file"
          onChange={(e) => {
            choose(e.target.files?.[0]);
            e.target.value = ""; // so choosing the same file again still triggers a change
          }}
        />
      </div>
      <p role="alert" className="mt-3 min-h-6 text-destructive">{problem}</p>
      <div className="mt-3 flex flex-wrap justify-between gap-3">
        <Button variant="ghost" onClick={onBack} disabled={upload.isPending}>
          <ArrowLeft aria-hidden /> Back
        </Button>
        <Button onClick={() => file && upload.mutate(file)} disabled={!file} busy={upload.isPending}>
          Upload CV
        </Button>
      </div>
    </Card>
  );
}
