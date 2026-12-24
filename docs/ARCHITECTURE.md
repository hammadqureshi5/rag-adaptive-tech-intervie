# Architecture

## The path of one interview

```
CV file ─ parse ─ anonymise ─ [candidate checks] ─ PII gate ─ LLM: skills ─┐
Job text ─ LLM: skills + seniority (title rule wins) ─ [recruiter corrects] ─┤
                                                                            ▼
                                     normalise skills ─ match ─ plan (budget, start tier, P0)
                                                                            │
        ┌───────────────────────────────────────────────────────────────────┘
        ▼
   stop rule? ── yes ──► report: numbers first, then LLM feedback text
        │ no
   choose skill ─ search bank ─ score ≥ θ ? ── yes ─► bank question
        ▲                                   └─ no ──► search passages ─ LLM writes question + key points
        │                                                                    │
   update P and tier ◄─ SBERT key-point score ◄─ candidate's answer ◄────────┘
```

## Where things are

| Folder | Role |
|---|---|
| `backend/app/ingest` | CV parsing, anonymisation, LLM extraction |
| `backend/app/skills` | Taxonomy, matching, planning |
| `backend/app/retrieval` | BM25, FAISS, rank fusion, cross-encoder, question-bank import |
| `backend/app/generation` | Retrieve-or-generate, feedback text, prompts |
| `backend/app/scoring` | SBERT key-point scoring and calibration |
| `backend/app/adaptive` | P and tier updates, skill selection, stop rule (pure functions) |
| `backend/app/report` | Fit score, verdicts, PDF and CSV |
| `backend/app/llm` | One interface with Ollama, Claude and mock versions |
| `backend/app/pipeline.py` | `InterviewSession`: joins the stages, no web or database code |
| `backend/app/workflow.py` | Background steps that move an interview between statuses |
| `backend/app/replay.py` | Recomputes a session from its log |
| `backend/app/api` | HTTP endpoints |
| `backend/eval` | Evaluation scripts. The app never imports them; it starts them as separate processes |
| `frontend/src/pages` | `candidate`, `recruiter`, `admin`, `research` |

## Rules the code enforces

| Rule | How |
|---|---|
| The LLM never affects a score directly | `scoring`, `adaptive` and `fit_score.py` may not import LLM code. Report numbers are fixed before feedback is written |
| The LLM never sees an answer | Answers appear in no prompt. A test plants a marker in the answers and searches every prompt |
| No identifiers reach the LLM | Extraction refuses text that still matches an identifier pattern |
| CV and job text are data | They are wrapped in tags, forged closing tags are neutralised, and prompts say to ignore instructions inside |
| One repair, no regeneration loop | Invalid JSON gets one local clean-up, then the best bank question is used and logged |
| The LLM judge stays offline | It exists only in `backend/eval` |

Each has a test. Two **indirect** influences remain and belong in the paper: the LLM writes the key points that answers to
generated questions are scored against, and it extracts the skills and claimed levels that set weights, starting tiers and P0.
Weights the LLM proposes for key points are ignored by default.

## Interview statuses

`processing → review → processing → ready → interviewing → reporting → completed`, or `failed`.
If the AI model cannot be reached while preparing, the interview returns to `review` so the candidate can try again.

After every step a full snapshot is saved, so a refresh or a server restart continues where it stopped. The question timer
starts when the question is first delivered. Only time with a question on screen counts towards the session limit.

## Reproducibility

- **Settings:** one file, `config/settings.yaml`. Each interview stores the values it started with.
- **Knowledge:** the bank, passages, taxonomy and calibration are copied to `logs/knowledge/<hash>` and each interview is tied
  to one copy, so later edits change neither running interviews nor replays.
- **Log:** `logs/<interview>.jsonl` has every search stage, decision, prompt hash, model reply, similarity, score and update.
- **Replay** recomputes everything except the LLM replies, which come from the log, and compares each number (tolerance 1e-6).
  Library versions are logged too, because a different version can change embeddings slightly.

## Choices that differ from the original brief

| Choice | Why |
|---|---|
| Bank questions are matched without CV evidence | With it, how much a CV said decided whether a candidate got bank or generated questions |
| At most four questions per skill | Otherwise job skills use the whole budget and CV-only skills can never be asked about |
| SBERT input length 512, not 256 | 400-token passages would be cut off |
| Verdict "insufficient evidence" | One answer cannot confirm or refute a claim |
| Skills that were not asked about are left out of the fit score | Coverage is shown beside it |
| A Claude refusal leads to a bank question, not another model | The recorded model stays correct |

## Limits

One server process, SQLite, one shared password, and access from this computer only. This suits a supervised study, not
production use.
