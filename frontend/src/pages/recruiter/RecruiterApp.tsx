import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CloudOff, FileQuestion, LogOut } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Route, Routes } from "react-router";
import { ApiError } from "@/api/client";
import { recruiterApi, setToken, useSignedIn } from "@/api/recruiter";
import { Shell, ThemeToggle } from "@/components/Shell";
import { SkipLink } from "@/components/SkipLink";
import { StatusMessage } from "@/components/StatusMessage";
import { Button } from "@/components/ui/button";
import { Card, Input } from "@/components/ui/primitives";
import { cn, errorMessage } from "@/lib/utils";
import { PassagesPage } from "@/pages/admin/PassagesPage";
import { QuestionsPage } from "@/pages/admin/QuestionsPage";
import { SettingsPage } from "@/pages/admin/SettingsPage";
import { TaxonomyPage } from "@/pages/admin/TaxonomyPage";
import { RatingPage } from "@/pages/research/RatingPage";
import { ResearchPage, RunPage } from "@/pages/research/ResearchPage";
import { ComparePage } from "./ComparePage";
import { InterviewDetailPage } from "./InterviewDetailPage";
import { JobPage } from "./JobPage";
import { JobsPage, NewJobPage } from "./JobsPage";

const NAV = [
  ["/recruiter", "Jobs"],
  ["/recruiter/questions", "Questions"],
  ["/recruiter/passages", "Passages"],
  ["/recruiter/skills", "Skills"],
  ["/recruiter/research", "Research"],
  ["/recruiter/settings", "Settings"],
] as const;

export default function RecruiterApp() {
  const signedIn = useSignedIn();
  const queryClient = useQueryClient();
  useEffect(() => {
    if (!signedIn) queryClient.clear(); // candidate data must not outlive the sign-in
  }, [signedIn, queryClient]);
  if (!signedIn) return <SignIn />;
  return (
    <div className="min-h-dvh">
      <SkipLink />
      <header className="border-b bg-card">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-2 px-4 lg:h-14 lg:flex-nowrap">
          <nav aria-label="Main" className="relative order-last -mx-4 flex w-screen overflow-x-auto px-2 lg:order-none lg:mx-0 lg:mr-auto lg:w-auto lg:px-0">
            {NAV.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === "/recruiter"}
                       className={({ isActive }) => cn("border-b-2 px-3 py-4 font-medium", isActive ? "border-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>
                {label}
              </NavLink>
            ))}
          </nav>
          <span className="mr-auto py-2 font-semibold lg:hidden">Interviews</span>
          <ThemeToggle />
          <Button variant="ghost" size="sm" onClick={() => setToken(null)}><LogOut aria-hidden /> Sign out</Button>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto max-w-6xl px-4 py-8">
        <Routes>
          <Route index element={<JobsPage />} />
          <Route path="jobs/new" element={<NewJobPage />} />
          <Route path="jobs/:id" element={<JobPage />} />
          <Route path="jobs/:id/compare" element={<ComparePage />} />
          <Route path="interviews/:id" element={<InterviewDetailPage />} />
          <Route path="questions" element={<QuestionsPage />} />
          <Route path="passages" element={<PassagesPage />} />
          <Route path="skills" element={<TaxonomyPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="research" element={<ResearchPage />} />
          <Route path="research/runs/:id" element={<RunPage />} />
          <Route path="research/rate/:id" element={<RatingPage />} />
          <Route path="*" element={<NotFound what="page" />} />
        </Routes>
      </main>
    </div>
  );
}

function SignIn() {
  const [password, setPassword] = useState("");
  const login = useMutation({ mutationFn: () => recruiterApi.login(password) });
  useEffect(() => {
    document.title = "Sign in";
  }, []);
  return (
    <Shell title="Interviews">
      <Card className="mx-auto max-w-md">
        <h1 className="text-2xl font-semibold">Sign in</h1>
        <form
          className="mt-6"
          onSubmit={(e) => {
            e.preventDefault();
            login.mutate();
          }}
        >
          <label htmlFor="password" className="font-medium">Password</label>
          <Input id="password" type="password" autoComplete="current-password" className="mt-2" value={password} autoFocus
                 onChange={(e) => setPassword(e.target.value)} aria-invalid={login.isError} aria-describedby="login-error" />
          <p id="login-error" role="alert" className="mt-2 min-h-6 text-destructive">{login.error && errorMessage(login.error)}</p>
          <Button type="submit" className="mt-2 w-full" busy={login.isPending} disabled={!password}>Sign in</Button>
        </form>
        <p className="mt-6 text-sm text-muted-foreground">
          If no password was set, the server prints one in its window when it starts.
        </p>
      </Card>
    </Shell>
  );
}

export function NotFound({ what }: { what: string }) {
  return (
    <StatusMessage icon={FileQuestion} title={`This ${what} was not found`} action={<Button asChild><Link to="/recruiter">Go to jobs</Link></Button>}>
      It may have been deleted.
    </StatusMessage>
  );
}

export function LoadError({ error, what, onRetry }: { error: unknown; what: string; onRetry: () => void }) {
  if (error instanceof ApiError && error.status === 404) return <NotFound what={what} />;
  return (
    <StatusMessage icon={CloudOff} title={`We could not load this ${what}`} action={<Button onClick={onRetry}>Try again</Button>}>
      {errorMessage(error)}
    </StatusMessage>
  );
}

export function PageTitle({ back, title, children }: { back?: { to: string; label: string }; title: string; children?: ReactNode }) {
  useEffect(() => {
    document.title = title;
  }, [title]);
  return (
    <div className="mb-6">
      {back && <Link to={back.to} className="text-sm text-muted-foreground underline underline-offset-4 hover:text-foreground">{back.label}</Link>}
      <div className="mt-1 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-semibold">{title}</h1>
        {children}
      </div>
    </div>
  );
}
