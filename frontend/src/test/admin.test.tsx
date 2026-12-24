import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { Toaster } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BankQuestion, RatingItem, RunDetail, ScriptInfo } from "@/api/admin";
import { setToken, type InterviewDetail } from "@/api/recruiter";
import { makeQueryClient } from "@/App";
import { axisRange } from "@/charts/IntervalPlot";
import { compareRows } from "@/lib/report";
import { nest } from "@/pages/admin/SettingsPage";
import { skillKey } from "@/pages/admin/TaxonomyPage";
import RecruiterApp from "@/pages/recruiter/RecruiterApp";
import interviewJson from "./fixtures/interview.json";

type Call = { method: string; path: string; body: any };
let calls: Call[];
let routes: Record<string, unknown>;

beforeEach(() => {
  calls = [];
  routes = {
    "/admin/taxonomy": { python: { display: "Python", aliases: ["py"], domain: "backend" }, react: { display: "React", aliases: [], domain: "frontend" } },
    "/admin/generated": [],
  };
  setToken("tok");
  vi.stubGlobal("scrollTo", () => {});
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const path = url.replace("/api", "");
    const method = init.method ?? "GET";
    calls.push({ method, path, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body });
    const reply = routes[method === "GET" ? path : `${method} ${path}`];
    if (reply === undefined) return new Response(JSON.stringify({ detail: `No route ${method} ${path}` }), { status: 404 });
    return new Response(JSON.stringify(reply), { status: 200 });
  });
});
const sent = (method: string) => calls.filter((c) => c.method === method);

function open(path: string) {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[`/recruiter/${path}`]}><Routes><Route path="/recruiter/*" element={<RecruiterApp />} /></Routes></MemoryRouter>
      <Toaster />
    </QueryClientProvider>,
  );
}

const bank = (id: string, extra: Partial<BankQuestion> = {}): BankQuestion => ({
  id, question: `Question ${id}?`, skill: "python", domain: "backend", tier: 1, bloom_level: "apply", reference_answers: ["Answer"], key_points: [{ text: "Point", weight: 2 }], source: "curated", ...extra,
});

describe("question bank", () => {
  beforeEach(() => {
    routes["/admin/questions"] = [bank("a"), bank("b", { skill: "react", tier: 3 }), bank("c", { source: "generated" })];
  });

  it("filters by skill, tier and source", async () => {
    open("questions");
    await screen.findByText("Question a?");
    await userEvent.selectOptions(screen.getByLabelText("Tier"), "3");
    expect(screen.getByRole("status")).toHaveTextContent("1 of 3 questions");
    expect(screen.queryByText("Question a?")).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Tier"), "");
    await userEvent.selectOptions(screen.getByLabelText("Source"), "generated");
    expect(screen.getByText("Question c?")).toBeVisible();
    expect(screen.queryByText("Question b?")).toBeNull();
  });

  it("keeps key-point weights when editing", async () => {
    routes["PUT /admin/questions/a"] = bank("a");
    open("questions");
    await userEvent.click(await screen.findByRole("button", { name: "Edit a" }));
    const dialog = within(screen.getByRole("dialog"));
    await userEvent.type(dialog.getByLabelText("Question"), " More");
    await userEvent.click(dialog.getByRole("button", { name: "Save question" }));
    await waitFor(() => expect(sent("PUT")).toHaveLength(1));
    expect(sent("PUT")[0]!.body).toMatchObject({ question: "Question a? More", key_points: [{ text: "Point", weight: 2 }] });
  });

  it("previews an import before adding anything", async () => {
    routes["POST /admin/questions/import?dry_run=true"] = { valid: 2, imported: 0, errors: ["row 3 (id=x): tier: too big"] };
    routes["POST /admin/questions/import?dry_run=false"] = { valid: 2, imported: 2, errors: [] };
    open("questions");
    fireEvent.change(await screen.findByLabelText("Import CSV file"), { target: { files: [new File(["x"], "q.csv")] } });
    expect(await screen.findByText("row 3 (id=x): tier: too big")).toBeVisible();
    expect(sent("POST").map((c) => c.path)).toEqual(["/admin/questions/import?dry_run=true"]);
    await userEvent.click(screen.getByRole("button", { name: "Add 2 questions" }));
    expect(await screen.findByText("2 questions added")).toBeInTheDocument();
  });

  it("lets an expert correct a generated question before approving it", async () => {
    routes["/admin/generated"] = [{ id: "g1", skill: "python", tier: 2, status: "pending", created_at: "", payload: { text: "Generated?", bloom_level: "apply", reference_answers: ["R"], key_points: [{ text: "K", weight: 1, source_passage_ids: ["p#1"] }], passages: [], provenance: { model: "m" } } }];
    routes["POST /admin/generated/g1/approve"] = bank("gen-g1");
    open("questions");
    await userEvent.click(await screen.findByRole("button", { name: "Waiting for review (1)" }));
    await userEvent.click(screen.getByRole("button", { name: "Edit, then approve" }));
    const dialog = within(screen.getByRole("dialog"));
    await userEvent.clear(dialog.getByLabelText("Question"));
    await userEvent.type(dialog.getByLabelText("Question"), "Better?");
    await userEvent.click(dialog.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(sent("POST")[0]?.body.question).toMatchObject({ question: "Better?", skill: "python", tier: 2 }));
  });
});

describe("skills", () => {
  it("edits the existing skill instead of making a new one", async () => {
    routes["PUT /admin/taxonomy/python"] = {};
    open("skills");
    await userEvent.click(await screen.findByRole("button", { name: "Edit Python" }));
    await userEvent.type(screen.getByLabelText("Other names"), ", python3");
    await userEvent.clear(screen.getByLabelText("Name"));
    await userEvent.type(screen.getByLabelText("Name"), "Python Language");
    await userEvent.click(screen.getByRole("button", { name: "Save skill" }));
    await waitFor(() => expect(sent("PUT")[0]).toMatchObject({ path: "/admin/taxonomy/python", body: { display: "Python Language", aliases: ["py", "python3"], domain: "backend" } }));
  });
  it("makes valid keys", () => {
    expect(["C++", "C#", "Node.js", " 3D Studio "].map(skillKey)).toEqual(["cpp", "csharp", "node_js", "d_studio"]);
  });
});

describe("settings", () => {
  const values = {
    adaptive: { alpha: 0.4, tau_high: 0.7, tau_low: 0.35, epsilon: 0.05, question_time_limit_s: 180, session_time_limit_s: 1800 },
    planner: { budgets: { intern: 8, junior: 8, mid: 10, senior: 12, lead: 12 }, max_questions_per_skill: 4 },
    generation: { mode: "hybrid", theta: 0.5 }, scoring: { covered_threshold: 0.55 }, report: { headline_estimate: "evidence_only" },
    llm: { provider: "mock", ollama_model: "q", anthropic_model: "c" }, candidate: { show_skill: true, show_scores: false, show_feedback: false, show_survey: true }, privacy: { store_raw_cv: false },
  };
  it("sends only what changed, in the units the server uses", async () => {
    routes["/admin/settings"] = { values, calibrated: false };
    routes["PATCH /admin/settings"] = { values, calibrated: false };
    open("settings");
    const minutes = await screen.findByLabelText("Minutes per question");
    expect(minutes).toHaveValue(3);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.change(minutes, { target: { value: "2.5" } });
    fireEvent.change(screen.getByLabelText("Questions, junior level"), { target: { value: "6" } });
    await userEvent.click(screen.getByLabelText("Show scores to candidates"));
    fireEvent.change(screen.getByLabelText(/newest answer/), { target: { value: "" } });
    expect(screen.getByText("Fill in every number.")).toBeVisible();
    fireEvent.change(screen.getByLabelText(/newest answer/), { target: { value: "0.4" } }); // back to the original
    await userEvent.click(screen.getByRole("button", { name: "Save 3 changes" }));
    await waitFor(() => expect(sent("PATCH")[0]?.body).toEqual({ adaptive: { question_time_limit_s: 150 }, planner: { budgets: { junior: 6 } }, candidate: { show_scores: true } }));
  });
  it("warns before data goes to an external model", async () => {
    routes["/admin/settings"] = { values, calibrated: false };
    open("settings");
    await userEvent.selectOptions(await screen.findByLabelText("Provider"), "anthropic");
    expect(screen.getByText(/Claude is an external service/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Test the model" })).toBeDisabled();
  });
  it("nests paths", () => expect(nest({ "a.b.c": 1, "a.d": 2 })).toEqual({ a: { b: { c: 1 }, d: 2 } }));
});

describe("research", () => {
  const script = (key: string, extra: Partial<ScriptInfo> = {}): ScriptInfo => ({ key, title: key, description: "", file: null, file_optional: false, has_file: false, has_sample: false, ...extra });
  const run: RunDetail = {
    id: "scoring-1", script: "scoring", status: "completed", error: null, started_at: "2026-12-24T10:00:00+00:00", finished_at: null, options: {}, log: "", files: [], has_calibration: true,
    summary: { synthetic: true, seed: 42, notes: ["A note."], plots: [{ title: "MAE", note: "", rows: [{ label: "Ours", value: 0.1, low: 0.05, high: 0.2 }] }], tables: [{ name: "t", title: "Table one", columns: ["Method", "MAE", "p MAE"], rows: [["Ours", 0.12345, 0.0002], ["Other", null, 0.04]], note: "" }] },
  };

  it("asks for consent before sending answers to the LLM judge", async () => {
    routes["/research/scripts"] = [script("scoring", { file: "scoring_dataset.csv", has_file: true })];
    routes["/research/runs"] = [];
    routes["/research/rating-sets"] = [];
    routes["POST /research/runs"] = run;
    routes["/research/runs/scoring-1"] = run;
    open("research");
    await userEvent.click(await screen.findByLabelText(/Include the LLM judge/));
    await userEvent.click(screen.getByRole("button", { name: "Run" }));
    expect(sent("POST")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Send and run" }));
    await waitFor(() => expect(sent("POST")[0]?.body).toEqual({ script: "scoring", use_sample: false, llm_judge: true }));
  });

  it("cannot start without data unless the sample is chosen", async () => {
    routes["/research/scripts"] = [script("retrieval", { file: "retrieval_labels.csv", has_sample: true })];
    routes["/research/runs"] = [];
    routes["/research/rating-sets"] = [];
    open("research");
    const sample = await screen.findByRole("checkbox", { name: /made-up sample data/ });
    expect(sample).toBeChecked();
    await userEvent.click(sample);
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
  });

  it("marks synthetic results and refuses their calibration", async () => {
    routes["/research/scripts"] = [];
    routes["/research/runs/scoring-1"] = run;
    open("research/runs/scoring-1");
    expect(await screen.findByText("Made-up data or a mock model.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Use it for new interviews" })).toBeDisabled();
    const cells = within(screen.getByRole("region", { name: "Table one" })).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual(["0.123", "<0.001", "–", "0.040"]);
    expect(screen.getByRole("figure")).toHaveAccessibleName("MAE. Ours: 0.10, from 0.05 to 0.20");
  });

  it("saves ratings and moves to the next question", async () => {
    const item = (id: string): RatingItem => ({ item_id: id, job_title: "Dev", skill: "Python", job_context: "", cv_evidence: "", question: `What is ${id}?`, reference_answer: "R", key_points: ["K"], rating: null });
    routes["/research/rating-sets/s/items?rater=R1"] = [item("Q001"), item("Q002")];
    routes["PUT /research/rating-sets/s/items/Q001"] = {};
    open("research/rate/s");
    await userEvent.type(await screen.findByLabelText("Your rater code"), "R1{Enter}");
    await screen.findByRole("heading", { name: "What is Q001?" });
    const save = screen.getByRole("button", { name: "Save and continue" });
    for (const [name, option] of [[/correct\?/, "5 Very good"], [/fit this job/, "4 Good"], [/clear\?/, "3 Acceptable"]] as const)
      await userEvent.click(within(screen.getByRole("group", { name })).getByLabelText(option));
    expect(save).toBeDisabled();
    await userEvent.click(screen.getByLabelText("Intermediate"));
    await userEvent.click(save);
    expect(await screen.findByRole("heading", { name: "What is Q002?" })).toBeVisible();
    expect(sent("PUT")[0]!.body).toEqual({ rater: "R1", correctness: 5, relevance: 4, clarity: 3, difficulty: 2, factual_error: false, comment: "" });
    expect(screen.getByText("1 of 2 rated")).toBeVisible();
  });
});

describe("chart helpers", () => {
  it("picks ranges that contain every value", () => {
    const row = (value: number, low: number, high: number) => [{ label: "x", value, low, high }];
    expect(axisRange(row(0.1, 0.05, 0.2))).toEqual([0, 0.25]);
    expect(axisRange(row(0.8, 0.7, 0.9))).toEqual([0, 1]);
    expect(axisRange(row(0.1, -0.2, 0.4))).toEqual([-1, 1]);
    expect(axisRange(row(4.2, 3.9, 4.6))).toEqual([0, 5]);
  });
  it("shows the estimate the headline score uses", () => {
    const detail = structuredClone(interviewJson) as unknown as InterviewDetail;
    const first = detail.report!.skills[0]!;
    expect(compareRows([detail])[0]!.values[0]).toBe(first.evidence_estimate);
    detail.report!.fit_estimate = "p_t";
    expect(compareRows([detail])[0]!.values[0]).toBe(first.p_final);
  });
});
