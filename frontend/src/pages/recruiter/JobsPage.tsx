import { useMutation, useQuery } from "@tanstack/react-query";
import { Briefcase, Plus, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { recruiterApi } from "@/api/recruiter";
import { Badge } from "@/components/badges";
import { StatusMessage } from "@/components/StatusMessage";
import { Button } from "@/components/ui/button";
import { Card, Input, Skeleton, Textarea } from "@/components/ui/primitives";
import { capitalise, formatDate } from "@/lib/report";
import { errorMessage } from "@/lib/utils";
import { LoadError, PageTitle } from "./RecruiterApp";

export function JobsPage() {
  const { data: jobs, error, refetch } = useQuery({
    queryKey: ["jobs"],
    queryFn: recruiterApi.jobs,
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === "processing") ? 1500 : false),
  });
  const newJob = <Button asChild><Link to="/recruiter/jobs/new"><Plus aria-hidden /> New job</Link></Button>;
  return (
    <>
      <PageTitle title="Jobs">{jobs && jobs.length > 0 && newJob}</PageTitle>
      {error ? (
        <LoadError error={error} what="list" onRetry={refetch} />
      ) : !jobs ? (
        <div className="space-y-3" aria-busy="true" aria-label="Loading">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      ) : jobs.length === 0 ? (
        <StatusMessage icon={Briefcase} title="Create your first job" action={newJob}>
          Paste a job description. The skills it asks for are found automatically, and you get a link to send to candidates.
        </StatusMessage>
      ) : (
        <ul className="divide-y rounded-xl border bg-card">
          {jobs.map((job) => (
            <li key={job.id} className="relative flex flex-wrap items-center gap-x-6 gap-y-1 px-5 py-4 first:rounded-t-xl last:rounded-b-xl hover:bg-muted">
              <div className="min-w-0 flex-1 basis-60">
                <Link to={`/recruiter/jobs/${job.id}`} className="font-medium after:absolute after:inset-0">{job.title}</Link>
                <p className="text-sm text-muted-foreground">
                  {job.profile && `${capitalise(job.profile.seniority)} level, ${job.profile.required_skills.length} required skills. `}
                  Created {formatDate(job.created_at)}
                </p>
              </div>
              {job.status === "processing" && <Badge>Finding skills</Badge>}
              {job.status === "failed" && <Badge tone="warning">Needs attention</Badge>}
              <p className="tabular-nums">{job.candidates} {job.candidates === 1 ? "candidate" : "candidates"}</p>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export function NewJobPage() {
  const navigate = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const create = useMutation({
    mutationFn: () => recruiterApi.createJob(title.trim(), description),
    onSuccess: (job) => navigate(`/recruiter/jobs/${job.id}`, { replace: true }),
  });
  const parse = useMutation({ mutationFn: recruiterApi.parseJobFile, onSuccess: ({ text }) => setDescription(text) });
  const problem = parse.error ?? create.error;
  return (
    <>
      <PageTitle back={{ to: "/recruiter", label: "Jobs" }} title="New job" />
      <Card>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <label htmlFor="title" className="font-medium">Job title</label>
          <p id="title-help" className="text-sm text-muted-foreground">Include the level, such as Junior or Senior. It sets the interview's length and difficulty.</p>
          <Input id="title" className="mt-2 max-w-xl" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} aria-describedby="title-help" autoFocus />

          <div className="mt-6 flex flex-wrap items-end justify-between gap-2">
            <label htmlFor="description" className="font-medium">Job description</label>
            <Button variant="outline" size="sm" busy={parse.isPending} onClick={() => input.current?.click()}>
              <Upload aria-hidden /> Fill from a file
            </Button>
            <input ref={input} type="file" accept=".pdf,.docx,.txt,.md" className="sr-only" tabIndex={-1} aria-label="Job description file"
                   onChange={(e) => {
                     const file = e.target.files?.[0];
                     e.target.value = "";
                     if (file) parse.mutate(file);
                   }} />
          </div>
          <Textarea id="description" className="mt-2 min-h-72" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={30000} />
          <p role="alert" className="mt-2 min-h-6 text-destructive">{problem && errorMessage(problem)}</p>
          <Button type="submit" className="mt-2" busy={create.isPending} disabled={title.trim().length < 2 || description.trim().length < 20}>
            Create job
          </Button>
        </form>
      </Card>
    </>
  );
}
