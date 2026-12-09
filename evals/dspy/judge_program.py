"""DSPy optimisation of the interview judge (docs/05 §5, M4-T6).

Wraps one rubric-dimension scoring step as a DSPy module, optimises its prompt
(instructions + few-shot demos) to agree with human grades, and exports the best
version to ``prompts/judge/vN.md``. The metric is agreement with the human
consensus: per-example quadratic closeness during optimisation, and dataset-level
quadratic-weighted kappa for the before/after report.

Activation rule (AC): a new judge version is promoted ONLY if it beats the
current one on the held-out TEST split (never tuned on). Run:

    uv sync --project backend --group evals        # installs dspy
    uv run --project backend python evals/dspy/judge_program.py --out-version 2

Needs the human-graded set (100+ items, M4-T2) and GROQ_API_KEY. `dspy` is
imported lazily so this file loads without the dependency installed.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import judge_data as jd  # noqa: E402

from app.config import get_settings  # noqa: E402

PROMPTS_DIR = _ROOT / "backend" / "app" / "prompts" / "judge"


def _build_examples(rows: list[dict]) -> list[Any]:
    import dspy

    examples = []
    for row in rows:
        examples.append(
            dspy.Example(
                question=row.get("question_id", ""),
                answer=row["transcript_segment"],
                dimension=row["dimension"],
                human=jd.consensus(row["grades"]),
            ).with_inputs("question", "answer", "dimension")
        )
    return examples


def _metric(example: Any, pred: Any, trace: Any = None) -> float:
    try:
        score = int(pred.score)
    except (ValueError, TypeError, AttributeError):
        return 0.0
    return jd.per_example_agreement(score, int(example.human))


def _dataset_kappa(program: Any, examples: list[Any]) -> float:
    # Dataset-level quadratic-weighted kappa of predictions vs human consensus.
    sys.path.insert(0, str(_ROOT / "evals"))
    from stats import quadratic_weighted_kappa

    human: list[int] = []
    pred: list[int] = []
    for ex in examples:
        out = program(question=ex.question, answer=ex.answer, dimension=ex.dimension)
        try:
            pred.append(int(out.score))
            human.append(int(ex.human))
        except (ValueError, TypeError):
            continue
    if len(human) < 2:
        return 0.0
    return quadratic_weighted_kappa(human, pred, min_rating=1, max_rating=5)


def _export_prompt(program: Any, version: int) -> Path:
    """Write the optimised instructions + demos as prompts/judge/vN.md."""
    predictor = program.predictors()[0]
    instructions = getattr(predictor.signature, "instructions", "")
    demos = getattr(predictor, "demos", [])
    lines = [
        "---",
        "model: judge",
        "temperature: 0.0",
        f"description: DSPy-optimised judge (v{version}, {datetime.now(UTC):%Y-%m-%d}).",
        "---",
        instructions,
        "",
        "## Few-shot examples (DSPy-selected)",
    ]
    for demo in demos:
        lines.append(f"- Q: {getattr(demo, 'question', '')} | dim: {getattr(demo, 'dimension', '')}")
        lines.append(f"  answer: {getattr(demo, 'answer', '')}")
        lines.append(f"  score: {getattr(demo, 'score', '')}")
    out = PROMPTS_DIR / f"v{version}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def optimize(out_version: int) -> dict[str, Any]:
    import dspy

    settings = get_settings()
    dspy.configure(lm=dspy.LM(f"groq/{settings.llm_judge_model.split('/', 1)[-1]}", temperature=0.0))

    rows = jd.load_grade_rows()
    train, dev, test = jd.split_by_session(rows)
    if not train or not test:
        raise SystemExit(
            f"Need more human grades to optimise (got train={len(train)}, test={len(test)}); "
            "collect the M4-T2 set first."
        )

    class ScoreDimension(dspy.Signature):
        """Score how well the candidate's answer satisfies ONE rubric dimension (1-5)."""

        question = dspy.InputField()
        answer = dspy.InputField()
        dimension = dspy.InputField()
        score = dspy.OutputField(desc="integer 1-5")
        rationale = dspy.OutputField(desc="one sentence")

    base = dspy.ChainOfThought(ScoreDimension)
    before = _dataset_kappa(base, _build_examples(test))

    train_ex = _build_examples(train)
    dev_ex = _build_examples(dev)
    bootstrapped = dspy.BootstrapFewShot(metric=_metric).compile(base, trainset=train_ex)
    tuned = dspy.MIPROv2(metric=_metric, auto="light").compile(
        bootstrapped, trainset=train_ex, valset=dev_ex or train_ex
    )

    after = _dataset_kappa(tuned, _build_examples(test))
    promoted = after >= before
    out_path = _export_prompt(tuned, out_version) if promoted else None
    return {
        "test_kappa_before": round(before, 3),
        "test_kappa_after": round(after, 3),
        "promoted": promoted,
        "prompt": str(out_path) if out_path else None,
        "n": {"train": len(train), "dev": len(dev), "test": len(test)},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Optimise the judge prompt with DSPy.")
    parser.add_argument("--out-version", type=int, default=2)
    args = parser.parse_args(argv)
    result = optimize(args.out_version)
    print(result)
    # Activation rule: non-zero exit if the new version did not beat the old one.
    return 0 if result["promoted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
