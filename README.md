# CV-Grounded Adaptive Technical Interview System

A research prototype. It reads a candidate's CV and a job description, runs a written technical interview whose
difficulty adapts to the answers, scores every answer with SBERT key-point similarity, and produces a report.

- The LLM extracts skills, writes questions and writes feedback text. **It never sees an answer and never sets a score.**
- Every step is logged, and any finished interview can be replayed from its log.
- Scores are **uncalibrated** until you fit them to expert scores. Do not use them for hiring decisions.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/PAPER_MAPPING.md](docs/PAPER_MAPPING.md).

## Set up on Windows

You need Windows 10 or 11, [Node.js](https://nodejs.org) 22 or newer, and either
[Miniconda](https://docs.conda.io/en/latest/miniconda.html) or [Python 3.11](https://www.python.org/downloads/).
Allow about 3 GB of disk space.

```powershell
powershell -ExecutionPolicy Bypass -File run.ps1 setup
Copy-Item .env.example .env      # then open .env and choose INTERVIEW_ADMIN_PASSWORD
```

The language models used for scoring and search (about 200 MB) download the first time you start the system.

## Run it

```powershell
powershell -ExecutionPolicy Bypass -File run.ps1 dev
```

Open <http://localhost:5173> and sign in. Press Ctrl+C to stop.

To try a full interview:
1. Choose **New job**, paste one of the descriptions from `data/sample_jds`, and create the job.
2. Copy the interview link and open it in a private browser window.
3. Upload a CV from `data/synthetic_cvs` and answer the questions.
4. Back in the first window, open the job and choose the candidate.

| Command (after `run.ps1`) | What it does |
|---|---|
| `setup` | Installs everything |
| `dev` | Starts the server and the website |
| `test` | Runs all tests |
| `demo` | Runs three simulated interviews in the terminal |
| `demo-link` | Creates a sample job and prints its interview link (while `dev` is running) |
| `api` | Starts only the server; API documentation is at <http://127.0.0.1:8000/docs> |

## Use a real AI model

The system starts with a mock model that only fills in templates. Change it under **Settings > AI model**, save, then
choose **Test the model**.

**Ollama (runs on your computer)**
1. Install it from <https://ollama.com/download>.
2. Run `ollama pull qwen2.5:7b-instruct` (about 5 GB).
3. Choose **Ollama on this computer**. Without a graphics card, expect a minute or more for each generated question.
   Candidates see a waiting message, and this time does not count against them.

**Claude API (external service)**
1. Put your key in `.env` as `ANTHROPIC_API_KEY=...` and restart.
2. Choose **Claude API**. Redacted CV text and job descriptions are sent to Anthropic, and use is billed to your account.
   The candidate's consent text changes to say so.

## Before you run a study

1. Have the consent text approved. It is in `frontend/src/pages/candidate/ApplyPage.tsx`. It names no contact person and
   gives no storage period, so add yours.
2. Have experts check the seed questions and passages. They were written for testing.
3. Calibrate: under **Research > Scoring agreement**, upload `scoring_dataset.csv`, run it, open the result and choose
   **Use it for new interviews**.
4. Decide on θ, the match needed to use a bank question. The default of 0.5 has not been calibrated, and few bank
   questions reach it.
5. Then leave the settings alone. Each interview keeps the settings and questions it started with, but comparing
   candidates is only fair if those are the same.

**`scoring_dataset.csv`** needs the columns `participant_id, question_id, question, answer, reference_answers, key_points,
split` and at least one starting with `expert`. Separate multiple references or key points with `|`. `split` is `train` or
`test`, and no participant may appear in both. See `data/sample_eval` for examples of every file.

## Evaluations

Run them under **Research**, or from the `backend` folder:

```powershell
..\.venv\python.exe -m eval.eval_scoring --data ..\data\scoring_dataset.csv
..\.venv\python.exe -m eval.eval_retrieval --data ..\data\retrieval_labels.csv
..\.venv\python.exe -m eval.eval_extraction --labels ..\data\extraction_labels.csv
..\.venv\python.exe -m eval.eval_generation_export --per-pair 3
..\.venv\python.exe -m eval.eval_generation_score --ratings ratings.csv --key key.csv
..\.venv\python.exe -m eval.eval_adaptive --simulate 400
```

Each takes `--seed` and writes CSV and LaTeX tables to `backend/eval/results`. Add `--help` for all options.
Results from made-up data are marked and must not be reported.

## Privacy

- Names, contact details, addresses, birth dates, ages and gender markers are removed from the CV before any AI model is
  used. This is not perfect, so candidates check and can hide more words first.
- Uploaded CVs are not kept, unless you turn that on, set `INTERVIEW_CV_KEY`, and the candidate also agrees.
- `data/app.db` and `logs/` contain redacted CVs and answers. Treat them as participant data. They are not committed to git.
- **Delete** on a candidate's page erases their database entry, log, survey and stored CV. A generated question you already
  approved stays in the bank.
- Anyone with a candidate's interview address can continue that interview.
- The server only accepts connections from this computer. Putting it online needs HTTPS and a proper security review.

## If something goes wrong

| Problem | What to do |
|---|---|
| "running scripts is disabled" | Use the full `powershell -ExecutionPolicy Bypass -File run.ps1 ...` form |
| Setup says the folder's path is too long | Move the project to a shorter path, such as `C:\interview` |
| Setup was interrupted | Run it again. It repairs a half-finished installation |
| Conda asks you to accept terms of service | Setup uses conda-forge, which does not need this. Run `run.ps1 setup` again rather than creating the environment by hand |
| "Port 5173 is already in use" | Another copy is running. Close its window |
| The sign-in password is not accepted | Check `.env`. Without a password there, a new one is printed at every start |
| "The language model could not be reached" | Start Ollama, or check your API key, then use **Settings > Test the model** |
| Settings changes seem to be ignored | They apply to interviews prepared afterwards. A `CVI_...` environment variable also overrides them |

## Docker

`docker-compose.yml` is included but **has not been tested**, because Docker was not available during development.
"# rag-adaptive-tech-intervie" 
