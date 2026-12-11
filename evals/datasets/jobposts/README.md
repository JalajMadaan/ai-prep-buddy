# Job-post topic-mapping dataset (M6-T3)

Hand-labelled job posts used to measure how well `JobPostService` maps a free-text
job description to the v1 taxonomy (`content/taxonomy.yaml`). The metric is topic
**precision / recall / F1** (see `evals/jobposts/metrics.py`).

## Format

`manifest.jsonl` — one JSON object per line (blank lines and `#` comments ignored):

| field | meaning |
|---|---|
| `id` | stable id for the post |
| `text` | the job description, **written in our own words** (never copied from a real posting) |
| `gold_topics` | the taxonomy ids a correct mapping should produce (the labels) |
| `title`, `company`, `seniority` | optional, for reference |
| `predicted_topics` | filled by `run.py --predict`; the mapper's output, cached for deterministic re-scoring |

## Labelling guidance

- Only tag a topic if the post **genuinely requires or prefers** it — don't tag
  everything plausible. Precision suffers if gold is bloated.
- Use ids that exist in `content/taxonomy.yaml` exactly.
- Aim for the role's real emphasis: a RAG role tags retrieval/RAG topics, not every
  LLM topic in existence.

## Growing to 20

The seed covers the main archetypes (RAG/AI engineer, classical DS, CV, ML
platform, LLM engineer, analytics DS, forward-deployed, forecasting). Add more to
reach the target of **20**, spreading across roles (data scientist, ML engineer,
AI engineer, lead DS, forward-deployed), seniorities and areas (classical ML, DL,
CV, time series, stats, SQL/analytics, DSA-heavy). Keep each post a few sentences.

## Running

```
make eval-jobposts              # score cached predictions (offline, deterministic)
python evals/jobposts/run.py --predict   # run the real pipeline, cache + score (needs GROQ + embeddings)
```
