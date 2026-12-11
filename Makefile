# AI Prep Buddy — task runner. See CLAUDE.md §7 for the full command surface.
# The backend is a uv project under backend/. Two run styles:
#   UVDIR  : run WITH cwd = backend/   (ruff, mypy, pytest read backend config)
#   UVPROJ : run WITH cwd = repo root  (pre-commit needs .git + config at root)
UVDIR  := uv run --directory backend
UVPROJ := uv run --project backend
UVEVAL := uv run --project backend --group evals
UVVOICE := uv run --project backend --group voice

.PHONY: setup fmt lint type test check \
        up down ps migrate revision prompts-sync dev worker voice test-int ingest import-questions \
        import-rubrics eval-retrieval eval-fast eval-full eval-sim eval-agreement eval-promptfoo \
        eval-dspy-judge eval-compare eval-gate eval-asr eval-jobposts eval-cache

# ---------- Working now (M0-T1) ----------
setup:            ## Install deps and git hooks
	uv sync --project backend
	$(UVPROJ) pre-commit install

fmt:              ## Auto-format
	$(UVDIR) ruff format .

lint:             ## Lint (and check formatting)
	$(UVDIR) ruff check .
	$(UVDIR) ruff format --check .

type:             ## Type-check (mypy --strict on app/)
	$(UVDIR) mypy

test:             ## Unit tests (no live infra needed)
	$(UVDIR) pytest -m "not integration"

check: lint type test   ## Lint + type-check + unit tests

# ---------- Local infrastructure (M0-T3) ----------
up:               ## Start Postgres, Redis, Qdrant and wait until healthy
	docker compose up -d --wait

down:             ## Stop infra (keep data); use `docker compose down -v` to wipe
	docker compose down

ps:               ## Show infra container status
	docker compose ps

# ---------- Stubs (land in later tickets) ----------
migrate:          ## Apply database migrations (alembic upgrade head)
	$(UVDIR) alembic upgrade head

revision:         ## Autogenerate a migration: make revision m="add x table"
	$(UVDIR) alembic revision --autogenerate -m "$(m)"

prompts-sync:     ## Validate all prompts (and push to Langfuse once configured)
	$(UVDIR) python -m app.prompts.sync

test-int:         ## Integration tests (requires `make up`)
	$(UVDIR) pytest -m integration

dev:              ## Run the API with reload on :8000 (docs at /docs)
	$(UVDIR) uvicorn app.main:app --reload --port 8000

worker:           ## Run the arq worker (interview scoring, reports, nightly jobs)
	$(UVDIR) arq app.workers.main.WorkerSettings

voice:            ## Run the LiveKit voice agent (needs --group voice + LiveKit keys)
	$(UVVOICE) python -m voice_agent dev

ingest:           ## Build the knowledge base from content/ (needs `make up`)
	$(UVDIR) python -m app.rag.ingest

eval-retrieval:   ## Retrieval eval (recall@k, MRR) -> evals/reports/
	$(UVPROJ) python evals/retrieval_eval.py

eval-agreement:   ## Human/judge agreement stats from human_grades.jsonl -> evals/reports/
	$(UVPROJ) python evals/stats.py --grades evals/datasets/human_grades.jsonl --bootstrap 1000

eval-sim:         ## Simulated-candidate judge eval (live Groq) -> evals/reports/
	$(UVPROJ) python evals/sim_candidates_run.py

eval-dspy-judge:  ## DSPy-optimise the judge prompt vs human grades (needs --group evals + grades)
	$(UVEVAL) python evals/dspy/judge_program.py --out-version 2

eval-compare:     ## Paired-bootstrap compare the two latest runs: make eval-compare suite=ragas metric=faithfulness
	$(UVPROJ) python evals/runner.py compare --suite $(suite) --metric $(metric)

eval-gate:        ## Fail if recorded evals breach a threshold or regress vs the last main run
	$(UVPROJ) python evals/gate.py

eval-asr:         ## ASR WER eval (with/without keyterms, needs --group evals) -> evals/reports/
	$(UVEVAL) python evals/asr/run.py

eval-jobposts:    ## Job-post topic-mapping eval (topic P/R/F1) -> evals/reports/
	$(UVPROJ) python evals/jobposts/run.py

eval-cache:       ## Study semantic-cache hit-rate eval -> evals/reports/
	$(UVPROJ) python evals/cache/run.py

import-questions: ## Import the seed question bank (needs `make up`)
	$(UVDIR) python -m app.quiz.importer

import-rubrics:   ## Import interview round rubrics (needs `make up`)
	$(UVDIR) python -m app.interview.rubrics

# promptfoo suites hit the eval-only API; start it first with EVAL_MODE=true
# (see evals/promptfoo/README.md). npx fetches promptfoo on first use.
eval-promptfoo:   ## promptfoo interviewer + study suites (needs API :8000, EVAL_MODE=true)
	npx --yes promptfoo@latest eval -c evals/promptfoo/interviewer.yaml
	npx --yes promptfoo@latest eval -c evals/promptfoo/study.yaml

eval-fast:        ## PR-sized eval subset (Ragas subset + promptfoo behaviour suites)
	$(UVEVAL) python evals/ragas_run.py --limit 5
	$(MAKE) eval-promptfoo

eval-full:        ## Full eval suite (all golden items + promptfoo + red team)
	$(UVEVAL) python evals/ragas_run.py --limit 0
	$(MAKE) eval-promptfoo
	npx --yes promptfoo@latest eval -c evals/promptfoo/redteam.yaml
