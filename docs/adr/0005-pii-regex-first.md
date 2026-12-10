# ADR 0005: PII masking — regex-first now, Presidio (NER) as a deferred upgrade

- **Status:** accepted
- **Date:** 2026-12-11
- **Milestone / ticket:** M6-T1

## Context
Resumes and job posts are user-supplied and carry personal data. CLAUDE.md
forbids storing raw PII in the DB, logs or traces, and forbids sending it to an
LLM unmasked, so `app/core/pii.py` must mask it before anything is persisted or
prompted. The build plan names **Presidio** for this. The M6-T1 acceptance test
only requires that fixtures with **phone numbers and emails** come out masked.

Constraint: Presidio (`presidio-analyzer`) pulls spaCy plus a language model —
the default `en_core_web_lg` is ~400 MB — which is a heavy install on the owner's
free/local Windows setup, and CLAUDE.md says not to add heavy dependencies
unprompted. Its value over regex is NER (names, addresses, orgs), not the
structured patterns (email/phone/URL) the AC is about.

## Options considered
1. **Presidio now.** Best coverage (names/addresses via NER). Cost: a large
   model download + spaCy wheels + slower cold start, for coverage the AC
   doesn't require yet.
2. **Regex-first `mask_pii()`** for email / phone / URL, behind a single
   interface, with Presidio as a documented drop-in later. Hits the AC, stays
   light and fully unit-testable, conservative about over-matching (year ranges
   and small counts survive). Cost: no name/address masking yet.
3. **No central masker** (mask ad hoc at call sites). Rejected — masking must be
   one well-tested chokepoint, not scattered.

## Decision
Take **option 2**: ship `app/core/pii.py::mask_pii` as regexes for email, URL and
phone now. Presidio NER is a future upgrade behind the *same* `mask_pii`
interface, added when we need name/address masking (e.g. before a wider launch)
or when running where the model download is acceptable (prod image).

## Consequences
- **Easier:** no heavy dependency or model download; masking is deterministic,
  fast and unit-tested (the AC fixtures); one interface to swap later.
- **Harder / gap:** names, physical addresses and org names are **not** masked
  yet — acceptable because resume facts we extract (skills, project tech) rarely
  need names, and the structured contact PII the AC targets is covered. Revisit
  when the threat model needs NER.
- **Measure / revisit:** add Presidio behind `mask_pii` when (a) we mask
  free-form resume prose containing names/addresses at rest, or (b) before a
  public launch; keep the regex pass as a fast first stage even then.
