import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FileQuestion } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import { Toaster } from "sonner";
import { ApiError } from "@/api/client";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { Shell } from "@/components/Shell";
import { StatusMessage } from "@/components/StatusMessage";
import { Card, Skeleton } from "@/components/ui/primitives";
import { ApplyPage } from "@/pages/candidate/ApplyPage";
import { InterviewPage } from "@/pages/candidate/InterviewPage";

// Separate bundle: candidates never download the dashboard or its charts.
const RecruiterApp = lazy(() => import("@/pages/recruiter/RecruiterApp"));

export function makeQueryClient() {
  return new QueryClient({
    // The default network mode silently pauses requests while offline, which looks like
    // endless loading. "always" lets them fail, so the page can say what is wrong.
    defaultOptions: {
      mutations: { networkMode: "always" },
      queries: {
        networkMode: "always",
        // Retry network trouble, not definite answers such as "not found".
        retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
      },
    },
  });
}

const Loading = () => (
  <Shell title="Interviews">
    <Card aria-busy="true" aria-label="Loading"><Skeleton className="h-8 w-1/2" /><Skeleton className="mt-6 h-48" /></Card>
  </Shell>
);

export function App() {
  const [client] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={client}>
      <ErrorBoundary>
      <BrowserRouter>
        <Routes>
          <Route path="/apply/:link" element={<ApplyPage />} />
          <Route path="/interview/:token" element={<InterviewPage />} />
          <Route path="/" element={<Navigate to="/recruiter" replace />} />
          <Route path="/recruiter/*" element={<Suspense fallback={<Loading />}><RecruiterApp /></Suspense>} />
          <Route
            path="*"
            element={
              <Shell>
                <StatusMessage icon={FileQuestion} title="There is no page here">
                  Open the interview link you were sent. If it does not work, ask the person who sent it for a new one.
                </StatusMessage>
              </Shell>
            }
          />
        </Routes>
      </BrowserRouter>
      </ErrorBoundary>
      <Toaster position="top-center" toastOptions={{ className: "!bg-card !text-foreground !border-border !font-sans" }} />
    </QueryClientProvider>
  );
}
