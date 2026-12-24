import { QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { Toaster } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { InterviewState } from "@/api/candidate";
import { makeQueryClient } from "@/App";
import { hideWords } from "@/lib/redaction";
import { formatClock } from "@/lib/utils";
import { ApplyPage, validateCv } from "@/pages/candidate/ApplyPage";
import { InterviewPage } from "@/pages/candidate/InterviewPage";

type Call = { method: string; path: string; body: any };
let calls: Call[];
let respond: (call: Call) => { status?: number; body?: unknown } | "offline";

beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body;
    const call = { method: init.method ?? "GET", path: url.replace("/api", ""), body };
    calls.push(call);
    const reply = respond(call);
    if (reply === "offline") throw new TypeError("Failed to fetch");
    const status = reply.status ?? 200;
    return new Response(status === 204 ? null : JSON.stringify(reply.body ?? {}), { status });
  });
});

const sent = (method: string, end: string) => calls.filter((c) => c.method === method && c.path.endsWith(end));

const base: InterviewState = { status: "interviewing", step: "interviewing", error: null, job_title: "Backend Developer", apply_link: "L", question: null };
const question = { id: "q1", number: 2, total: 8, text: "Explain `yield`.", skill: "Python", time_limit_s: 180, remaining_s: 180, draft: "" };

function open(path: string) {
  const client = makeQueryClient();
  const defaults = client.getDefaultOptions();
  client.setDefaultOptions({ ...defaults, queries: { ...defaults.queries, retry: false } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/apply/:link" element={<ApplyPage />} />
          <Route path="/interview/:token" element={<InterviewPage />} />
        </Routes>
      </MemoryRouter>
      <Toaster />
    </QueryClientProvider>,
  );
}

const serve = (state: Partial<InterviewState>) => {
  respond = ({ method }) => (method === "GET" ? { body: { ...base, ...state } } : method === "PUT" ? { status: 204 } : { status: 202, body: { accepted: true } });
};

/** Renders with fake timers already running and waits for the first response. */
async function openWithFakeTimers() {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "setTimeout", "clearTimeout", "performance", "Date"] });
  open("/interview/T");
  await tick(50);
}
const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

describe("interview screen", () => {
  it("shows the question, progress and skill, but no tier or source", async () => {
    serve({ question });
    open("/interview/T");
    expect(await screen.findByRole("heading", { name: /Explain yield/ })).toBeVisible();
    expect(screen.getByText("Question 2 of 8")).toBeVisible();
    expect(screen.getByText("Python")).toBeVisible();
    expect(screen.getByRole("textbox", { name: "Your answer" })).toHaveFocus();
    expect(document.body.textContent).not.toMatch(/tier|score|generated/i);
  });

  it("counts down, warns at 30 seconds and asks what to do when time runs out", async () => {
    serve({ question: { ...question, remaining_s: 32 } });
    await openWithFakeTimers();
    expect(screen.getByRole("timer")).toHaveTextContent("0:32");
    expect(screen.queryByText(/About 30 seconds left/)).toBeNull();
    await tick(2500);
    expect(screen.getByText(/About 30 seconds left/)).toBeInTheDocument();
    await tick(30000);
    const dialog = screen.getByRole("alertdialog");
    expect(dialog).toHaveTextContent("Time is up for this question");
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep writing" }));
    await tick(5000);
    expect(screen.queryByRole("alertdialog")).toBeNull(); // asked once only
    expect(sent("POST", "/answer")).toHaveLength(0); // never submitted without asking
    expect(screen.getByRole("timer")).toHaveTextContent("Time is up");
  });

  it("autosaves changes only, every few seconds", async () => {
    serve({ question });
    await openWithFakeTimers();
    const box = screen.getByRole("textbox", { name: "Your answer" });
    fireEvent.change(box, { target: { value: "It pauses" } });
    expect(sent("PUT", "/draft")).toHaveLength(0);
    await tick(3100);
    expect(sent("PUT", "/draft").map((c) => c.body)).toEqual([{ question_id: "q1", text: "It pauses" }]);
    expect(screen.getByText("Saved")).toBeInTheDocument();
    await tick(9000);
    expect(sent("PUT", "/draft")).toHaveLength(1);
  });

  it("restores a server draft, and prefers newer text kept in the tab", async () => {
    serve({ question: { ...question, draft: "from server" } });
    const first = open("/interview/T");
    expect(await screen.findByDisplayValue("from server")).toBeVisible();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "newer, not yet saved" } });
    first.unmount();
    open("/interview/T");
    expect(await screen.findByDisplayValue("newer, not yet saved")).toBeVisible();
  });

  it("submits once, then shows the next question with an empty box", async () => {
    let state: InterviewState = { ...base, question };
    respond = ({ method, path }) => {
      if (path.endsWith("/answer")) state = { ...base, question: { ...question, id: "q2", number: 3, text: "Next one" } };
      return method === "GET" ? { body: state } : { status: method === "PUT" ? 204 : 202, body: { accepted: true } };
    };
    open("/interview/T");
    await userEvent.type(await screen.findByRole("textbox"), "My answer");
    await userEvent.dblClick(screen.getByRole("button", { name: "Submit answer" }));
    expect(await screen.findByRole("heading", { name: "Next one" })).toBeVisible();
    expect(sent("POST", "/answer").map((c) => c.body)).toEqual([{ question_id: "q1", text: "My answer" }]);
    expect(screen.getByRole("textbox")).toHaveValue("");
    expect(sessionStorage.getItem("draft:q1")).toBeNull();
  });

  it("keeps the text when submitting fails", async () => {
    respond = ({ method, path }) => (path.endsWith("/answer") ? "offline" : method === "GET" ? { body: { ...base, question } } : { status: 204 });
    open("/interview/T");
    await screen.findByRole("textbox");
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    window.dispatchEvent(new Event("offline"));
    await userEvent.type(screen.getByRole("textbox"), "Precious");
    await userEvent.click(screen.getByRole("button", { name: "Submit answer" }));
    expect(await screen.findByText(/could not be reached/)).toBeInTheDocument();
    expect(screen.getByRole("textbox")).toHaveValue("Precious");
    expect(screen.getByRole("textbox")).toBeEnabled();
  });

  it("confirms before sending an empty answer", async () => {
    serve({ question });
    open("/interview/T");
    await userEvent.click(await screen.findByRole("button", { name: "Submit answer" }));
    expect(sent("POST", "/answer")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Skip question" }));
    await waitFor(() => expect(sent("POST", "/answer")).toHaveLength(1));
  });

  it("inserts a fenced code block and toggles the code font", async () => {
    serve({ question: { ...question, draft: "See:" } });
    open("/interview/T");
    const box = await screen.findByRole<HTMLTextAreaElement>("textbox");
    box.setSelectionRange(4, 4);
    await userEvent.click(screen.getByRole("button", { name: "Insert code block" }));
    expect(box).toHaveValue("See:\n```\n\n```\n");
    const toggle = screen.getByRole("button", { name: "Code font" });
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(box).toHaveClass("font-mono");
  });

  it("polls while the next question is prepared", async () => {
    serve({ question: null });
    await openWithFakeTimers();
    expect(screen.getByText("Preparing your next question")).toBeInTheDocument();
    serve({ question });
    await tick(1100);
    expect(screen.getByText("Question 2 of 8")).toBeInTheDocument();
  });

  it("ends early only after confirmation", async () => {
    serve({ question });
    open("/interview/T");
    await userEvent.click(await screen.findByRole("button", { name: "End interview" }));
    expect(sent("POST", "/end")).toHaveLength(0);
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "End interview" }));
    await waitFor(() => expect(sent("POST", "/end")).toHaveLength(1));
  });
});

describe("before and after the interview", () => {
  const job = { title: "Backend Developer", open: true, max_questions: 8, question_time_limit_s: 180, session_time_limit_s: 1800, max_upload_mb: 5, stores_raw_cv: false, llm_is_external: true };

  it("requires consent, validates the file and uploads it", async () => {
    respond = ({ method, path }) =>
      method === "POST" ? { status: 202, body: { token: "T" } } : path.startsWith("/apply") ? { body: job } : { body: { ...base, status: "processing", step: "anonymising" } };
    open("/apply/L");
    expect(await screen.findByText("Up to 8")).toBeVisible();
    expect(screen.getByText("30 minutes at most")).toBeVisible();
    expect(screen.getByText(/external AI service/)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Continue to CV upload" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Tick the box above");
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(screen.getByRole("button", { name: "Continue to CV upload" }));

    const input = screen.getByLabelText("CV file");
    fireEvent.change(input, { target: { files: [new File(["x"], "cv.txt")] } });
    expect(screen.getByRole("alert")).toHaveTextContent("Choose a PDF or DOCX file.");
    expect(screen.getByRole("button", { name: "Upload CV" })).toBeDisabled();
    fireEvent.change(input, { target: { files: [new File(["x"], "cv.pdf")] } });
    await userEvent.click(screen.getByRole("button", { name: "Upload CV" }));
    expect(await screen.findByText("Removing personal details", { selector: "li" })).toHaveAttribute("aria-current", "step");
    expect(sent("POST", "/apply/L")[0]!.body.get("consent")).toBe("true");
  });

  it("explains a bad link and a closed interview", async () => {
    respond = () => ({ status: 404, body: { detail: "x" } });
    const first = open("/apply/L");
    expect(await screen.findByText("This link is not valid")).toBeVisible();
    first.unmount();
    respond = () => ({ body: { ...job, open: false } });
    open("/apply/L");
    expect(await screen.findByText("This interview is not open yet")).toBeVisible();
  });

  it("lets the candidate hide more words before anything is used", async () => {
    serve({ status: "review", redacted_cv: "[NAME] worked at Acme. ACME built tools.", redactions: { NAME: 1 } });
    open("/interview/T");
    const region = await screen.findByRole("region", { name: /Your CV/ });
    const entry = screen.getByLabelText("Hide a word or phrase");
    await userEvent.type(entry, "Nowhere{Enter}");
    expect(screen.getByText('"Nowhere" does not appear in the text.')).toBeVisible();
    await userEvent.clear(entry);
    await userEvent.type(entry, "acme{Enter}");
    expect(region).toHaveTextContent("[NAME] worked at [HIDDEN]. [HIDDEN] built tools.");
    await userEvent.click(screen.getByRole("button", { name: /This looks right/ }));
    await waitFor(() => expect(sent("POST", "/confirm")[0]?.body).toEqual({ hide: ["acme"] }));
  });

  it("offers a new upload after a failure", async () => {
    serve({ status: "failed", error: "This PDF could not be read." });
    open("/interview/T");
    expect(await screen.findByText("This PDF could not be read.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Upload a CV again" })).toHaveAttribute("href", "/apply/L");
  });

  it("sends the optional survey", async () => {
    serve({ status: "completed", survey: "open" });
    open("/interview/T");
    const fair = await screen.findByRole("group", { name: "The interview felt fair." });
    expect(screen.getByRole("button", { name: "Send survey" })).toBeDisabled();
    await userEvent.click(within(fair).getByRole("radio", { name: "Agree" }));
    await userEvent.click(screen.getByRole("button", { name: "Send survey" }));
    await waitFor(() => expect(sent("POST", "/survey")[0]?.body).toEqual({ ratings: { fairness: 4 }, comment: "" }));
  });
});

describe("helpers", () => {
  it("hides words exactly as the backend does", () => {
    // Same case as test_hide_words_ignores_case_and_matches_whole_words in the backend.
    expect(hideWords("Acme Ltd, ACME and Acmeology. C++ at acme.", ["acme", "c++"])).toBe("[HIDDEN] Ltd, [HIDDEN] and Acmeology. [HIDDEN] at [HIDDEN].");
    expect(hideWords("a-b (x)", ["a-b", "(x)"])).toBe("[HIDDEN] [HIDDEN]");
  });
  it("formats the clock and checks files", () => {
    expect([formatClock(185), formatClock(0.2), formatClock(-3)]).toEqual(["3:05", "0:01", "0:00"]);
    expect(validateCv(new File(["x"], "CV.PDF"), 5)).toBeNull();
    expect(validateCv(new File([], "cv.pdf"), 5)).toMatch(/empty/);
    expect(validateCv(new File([new Uint8Array(1100000)], "cv.docx"), 1)).toMatch(/larger than 1 MB/);
  });
});
