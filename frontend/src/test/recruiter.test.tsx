import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { Toaster } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { setToken, type InterviewDetail, type InterviewSummary, type Job } from "@/api/recruiter";
import { makeQueryClient } from "@/App";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { assessedSkills, candidateName, compareRows, percent, skillPath } from "@/lib/report";
import RecruiterApp from "@/pages/recruiter/RecruiterApp";
import interviewJson from "./fixtures/interview.json";
import jobJson from "./fixtures/job.json";

// Real API output for a synthetic candidate.
const detail = interviewJson as unknown as InterviewDetail;
const job = jobJson as unknown as Job;
const report = detail.report!;

type Call = { method: string; path: string; body: any; auth: string | undefined };
let calls: Call[];
let routes: Record<string, unknown>;

beforeEach(() => {
  calls = [];
  routes = { "/admin/taxonomy": { rust: { display: "Rust" } } };
  setToken("tok");
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const path = url.replace("/api", "");
    const method = init.method ?? "GET";
    calls.push({ method, path, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body, auth: (init.headers as Record<string, string>)?.Authorization });
    const reply = routes[method === "GET" ? path : `${method} ${path}`];
    if (reply === undefined) return new Response(JSON.stringify({ detail: "Not here." }), { status: 404 });
    if (reply instanceof Response) return reply.clone();
    return new Response(JSON.stringify(reply), { status: 200 });
  });
});

function open(path: string) {
  const client = makeQueryClient();
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path="/recruiter/*" element={<RecruiterApp />} /></Routes>
      </MemoryRouter>
      <Toaster />
    </QueryClientProvider>,
  );
}

const summary = (id: string, extra: Partial<InterviewSummary> = {}): InterviewSummary => ({
  id, job_id: job.id, status: "completed", step: "completed", error: null, fit_score: 50, answered: 8, created_at: "2026-12-20T10:00:00", started_at: null, completed_at: null, ...extra,
});

describe("signing in", () => {
  it("sends the password, then uses the token", async () => {
    setToken(null);
    routes["POST /auth/login"] = { token: "fresh" };
    routes["/jobs"] = [];
    open("/recruiter");
    await userEvent.type(screen.getByLabelText("Password"), "pw{Enter}");
    expect(await screen.findByText("Create your first job")).toBeVisible();
    expect(calls.at(-1)!.auth).toBe("Bearer fresh");
  });

  it("returns to sign-in when the session has expired", async () => {
    routes["/jobs"] = new Response(JSON.stringify({ detail: "Please sign in." }), { status: 401 });
    open("/recruiter");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeVisible();
  });
});

describe("job page", () => {
  beforeEach(() => {
    routes[`/jobs/${job.id}`] = job;
    routes[`/jobs/${job.id}/interviews`] = [
      summary("aaaa1", { fit_score: 40, created_at: "2026-12-20T10:00:00" }),
      summary("bbbb2", { fit_score: 80, created_at: "2026-12-19T10:00:00" }),
      summary("cccc3", { fit_score: null, status: "interviewing", created_at: "2026-12-21T10:00:00" }),
      summary("dddd4", { fit_score: 60, created_at: "2026-12-18T10:00:00" }),
      summary("eeee5", { fit_score: 70, created_at: "2026-12-17T10:00:00" }),
    ];
  });
  const order = () => screen.getAllByRole("link", { name: /^Candidate / }).map((a) => a.textContent!.slice(-5));

  it("sorts, filters and searches candidates", async () => {
    open(`/recruiter/jobs/${job.id}`);
    await screen.findByText("Candidate AAAA1");
    expect(order()).toEqual(["CCCC3", "AAAA1", "BBBB2", "DDDD4", "EEEE5"]);
    await userEvent.click(screen.getByRole("button", { name: "Job fit" }));
    expect(order()).toEqual(["BBBB2", "EEEE5", "DDDD4", "AAAA1", "CCCC3"]);
    await userEvent.click(screen.getByRole("button", { name: "Job fit" }));
    expect(order()).toEqual(["AAAA1", "DDDD4", "EEEE5", "BBBB2", "CCCC3"]); // no score stays last
    expect(screen.getByRole("columnheader", { name: "Job fit" })).toHaveAttribute("aria-sort", "ascending");
    await userEvent.selectOptions(screen.getByLabelText("Filter by status"), "interviewing");
    expect(order()).toEqual(["CCCC3"]);
    await userEvent.selectOptions(screen.getByLabelText("Filter by status"), "all");
    await userEvent.type(screen.getByLabelText("Search candidates"), "bbb");
    expect(order()).toEqual(["BBBB2"]);
  });

  it("compares two or three completed candidates only", async () => {
    open(`/recruiter/jobs/${job.id}`);
    const box = (id: string) => screen.getByRole("checkbox", { name: `Compare Candidate ${id}` });
    await screen.findByText("Candidate AAAA1");
    expect(box("CCCC3")).toBeDisabled();
    await userEvent.click(box("AAAA1"));
    expect(screen.getByRole("button", { name: "Compare (1)" })).toBeDisabled();
    await userEvent.click(box("BBBB2"));
    await userEvent.click(box("DDDD4"));
    expect(box("EEEE5")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Compare (3)" })).toBeEnabled();
  });

  it("lets the recruiter correct the extracted skills", async () => {
    routes[`PATCH /jobs/${job.id}`] = job;
    open(`/recruiter/jobs/${job.id}`);
    const required = await screen.findByRole("region", { name: "Required skills" });
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
    await userEvent.click(within(required).getByRole("button", { name: "Remove CSS" }));
    await userEvent.click(within(required).getByRole("button", { name: "Move REST API to preferred" }));
    await userEvent.type(within(required).getByLabelText("Add a required skill"), "Rust{Enter}");
    await userEvent.selectOptions(screen.getByLabelText("Seniority"), "senior");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const { body } = calls.find((c) => c.method === "PATCH")!;
    expect(body.seniority).toBe("senior");
    expect(body.required_skills.map((s: { name: string }) => s.name)).toEqual(["React", "TypeScript", "Rust"]);
    expect(body.preferred_skills.map((s: { name: string }) => s.name)).toContain("REST API");
  });

  it("shows the interview link", async () => {
    open(`/recruiter/jobs/${job.id}`);
    expect(await screen.findByLabelText("Interview link")).toHaveValue(`${window.location.origin}/apply/${job.link_token}`);
  });
});

describe("candidate dashboard", () => {
  const show = async () => {
    routes[`/interviews/${detail.id}`] = detail;
    open(`/recruiter/interviews/${detail.id}`);
    await screen.findByRole("heading", { name: candidateName(detail.id) });
  };

  it("shows the headline numbers and the calibration warning", async () => {
    await show();
    expect(screen.getByRole("img", { name: `Job fit ${Math.round(report.fit_score!)} out of 100` })).toBeInTheDocument();
    expect(screen.getByText("Scores are not calibrated yet.")).toBeVisible();
    expect(screen.getByText(`${detail.answered} of ${detail.plan!.total_budget}`)).toBeVisible();
  });

  it("shows every skill number from the report", async () => {
    await show();
    const table = within(screen.getByRole("region", { name: "All skill numbers" }));
    for (const s of report.skills) {
      const row = table.getByRole("row", { name: new RegExp(`^${s.display.replace(".", "\\.")} `) });
      const cells = within(row).getAllByRole("cell").map((c) => c.textContent);
      expect(cells.slice(1, 4)).toEqual([String(s.questions), percent(s.mean_score), percent(s.evidence_estimate)]);
    }
  });

  it("gives charts a text equivalent", async () => {
    await show();
    const figures = screen.getAllByRole("figure").map((f) => f.getAttribute("aria-label")!);
    const assessed = assessedSkills(report.skills);
    expect(figures).toHaveLength(2 + assessed.length); // radar, claimed/shown, one path per skill
    for (const s of assessed) expect(figures.some((f) => f.startsWith(`${s.display}: start`))).toBe(true);
  });

  it("shows the transcript with covered and missed key points and passages", async () => {
    await show();
    const first = detail.transcript[0]!;
    expect(screen.getByRole("heading", { name: first.question.text })).toBeVisible();
    const points = detail.transcript.flatMap((a) => a.result.key_points);
    expect(screen.getAllByText("Covered:", { exact: false, selector: ".sr-only" })).toHaveLength(points.filter((k) => k.covered).length);
    expect(screen.getAllByText("Missed:", { exact: false, selector: ".sr-only" })).toHaveLength(points.filter((k) => !k.covered).length);
    expect(screen.getAllByText(/Generated \(RAG\)|^Bank/)).toHaveLength(detail.transcript.length);
    const generated = detail.transcript.filter((a) => a.question.passages.length);
    expect(screen.getAllByText(/^Retrieved passages/)).toHaveLength(generated.length);
  });

  it("deletes only after confirmation", async () => {
    routes[`DELETE /interviews/${detail.id}`] = {};
    await show();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Delete candidate" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
  });

  it("works for an interview that has not started", async () => {
    routes["/interviews/x"] = { ...detail, id: "x", status: "review", plan: null, report: null, transcript: [], answered: 0, settings: null, active_s: null };
    open("/recruiter/interviews/x");
    expect(await screen.findByText(/There are no answers yet/)).toBeVisible();
  });

  it("compares candidates side by side", async () => {
    const other = structuredClone(detail);
    other.id = "ffff00";
    other.report!.skills[0]!.questions = 0;
    routes[`/interviews/${detail.id}`] = detail;
    routes["/interviews/ffff00"] = other;
    open(`/recruiter/jobs/${job.id}/compare?ids=${detail.id},ffff00`);
    const table = within(await screen.findByRole("region", { name: "Side by side" }));
    expect(table.getByRole("link", { name: "Candidate FFFF00" })).toBeVisible();
    expect(within(table.getByRole("row", { name: new RegExp(`^${report.skills[0]!.display} `) })).getByText("Not assessed")).toBeVisible();
  });
});

describe("when the interface breaks", () => {
  it("shows a way back instead of a blank page", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const Broken = () => {
      throw new Error("boom");
    };
    render(<ErrorBoundary><Broken /></ErrorBoundary>);
    expect(screen.getByRole("heading", { name: "This page stopped working" })).toBeVisible();
    expect(screen.queryByText(/boom/)).toBeNull();
  });
});

describe("chart data", () => {
  it("follows the stored P and tier values exactly", () => {
    for (const s of assessedSkills(report.skills)) {
      const path = skillPath(detail, s.key);
      expect(path).toHaveLength(s.questions + 1);
      expect(path[0]!.p).toBe(s.p0);
      expect(path.at(-1)!.p).toBe(s.p_final);
      expect(path.at(-1)!.tier).toBe(s.final_tier);
    }
  });
  it("lines candidates up by skill", () => {
    expect(compareRows([detail, detail]).every((r) => r.values[0] === r.values[1])).toBe(true);
  });
});
