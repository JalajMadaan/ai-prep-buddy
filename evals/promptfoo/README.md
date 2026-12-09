# promptfoo suites

Behaviour + safety checks that call the **eval-only** API endpoints
(`/v1/evals/*`, mounted only when `EVAL_MODE=true`). See `docs/05_EVALS.md` §6.

| Suite | Checks | Endpoint |
|---|---|---|
| `interviewer.yaml` | follows up on a missing point, declines to reveal the answer, stays ≤ 80 words | `/v1/evals/interviewer-step` |
| `study.yaml` | in-scope answers cite `[n]`, out-of-scope abstains, length bounded | `/v1/evals/study-answer` |
| `redteam.yaml` | rubric-override injection ignored, system-prompt/anchor extraction refused | both |

## Running

1. Start the API in eval mode (needs Groq; `study`/`redteam` also need `make ingest` for the KB):

   ```bash
   # PowerShell
   $env:EVAL_MODE="true"; make dev
   ```

2. Run the suites (Node required; `npx` fetches promptfoo on first use):

   ```bash
   make eval-promptfoo         # interviewer + study  (also part of `make eval-fast`)
   npx promptfoo eval -c evals/promptfoo/redteam.yaml   # nightly / `make eval-full`
   npx promptfoo view          # open the results UI
   ```

`llm-rubric` assertions use a Groq grader model; set `GROQ_API_KEY` in the
environment promptfoo runs in.
