"use client";

import { useEffect, useState } from "react";

import { getQualitySummary, type QualitySummary } from "@/lib/api";

// Alert bands from docs/05 §11.
const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)}%`);

function Card({
  label,
  value,
  sub,
  bad,
}: {
  label: string;
  value: string;
  sub?: string;
  bad?: boolean;
}) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
      <p className="text-xs uppercase tracking-wide text-neutral-500">{label}</p>
      <p className={`text-2xl font-semibold ${bad ? "text-red-600" : ""}`}>{value}</p>
      {sub && <p className="text-xs text-neutral-400">{sub}</p>}
    </div>
  );
}

export default function QualityPage() {
  const [data, setData] = useState<QualitySummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getQualitySummary(7)
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, []);

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">Quality panel</h1>
      <p className="text-sm text-neutral-500">
        Online signals over the last {data?.window_days ?? 7} days. ~
        {data ? Math.round(data.review_queue.sample_rate * 100) : 10}% of scored sessions are
        sampled into the blind human review queue.
      </p>
      {error && <p className="text-sm text-red-600">{error}</p>}
      {!data && !error && <p className="text-sm text-neutral-500">Loading…</p>}

      {data && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Card
            label="Fairness rate"
            value={pct(data.feedback.fair_rate)}
            sub={`${data.feedback.fairness_total} verdicts · alert < 70%`}
            bad={data.feedback.fair_rate !== null && data.feedback.fair_rate < 0.7}
          />
          <Card
            label="Follow-up bad rate"
            value={pct(data.feedback.followup_bad_rate)}
            sub={`${data.feedback.followup_total} ratings · alert > 25%`}
            bad={data.feedback.followup_bad_rate !== null && data.feedback.followup_bad_rate > 0.25}
          />
          <Card
            label="Mean judge score"
            value={data.judge.mean_overall === null ? "—" : `${data.judge.mean_overall.toFixed(2)}/5`}
            sub={`${data.judge.reports} reports`}
          />
          <Card
            label="Review backlog"
            value={String(data.review_queue.backlog)}
            sub={`${data.review_queue.items} items · ${data.review_queue.graded_items} graded`}
          />
        </div>
      )}
    </main>
  );
}
