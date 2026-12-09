"use client";

import { useCallback, useEffect, useState } from "react";

import { getReport, submitFeedback, type InterviewReport } from "@/lib/api";

export default function ReportClient({ id }: { id: string }) {
  const [report, setReport] = useState<InterviewReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [fairnessSent, setFairnessSent] = useState<string | null>(null);

  // Set state only in async callbacks (not synchronously in the effect body).
  const runFetch = useCallback(() => {
    getReport(id)
      .then(setReport)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load report"))
      .finally(() => setLoading(false));
  }, [id]);

  useEffect(() => {
    runFetch();
  }, [runFetch]);

  function refresh() {
    setLoading(true);
    setError(null);
    runFetch();
  }

  async function rate(rating: "fair" | "unfair") {
    try {
      await submitFeedback({ kind: "fairness", rating, session_id: id });
      setFairnessSent(rating);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to send feedback");
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">Interview report</h1>
      {error && <p className="text-sm text-red-600">{error}</p>}

      {loading && <p className="text-sm text-neutral-500">Loading…</p>}

      {!loading && !report && (
        <div className="rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
          <p className="text-sm">
            Report not ready yet — the scorer runs in the background (start it with{" "}
            <code>make worker</code>).
          </p>
          <button
            onClick={refresh}
            className="mt-3 rounded-lg bg-neutral-900 px-4 py-2 text-sm text-white dark:bg-white dark:text-neutral-900"
          >
            Refresh
          </button>
        </div>
      )}

      {report && (
        <>
          <div className="rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
            <p className="text-lg font-medium">Overall: {report.overall.toFixed(1)} / 5</p>
            {report.weakest_dimension && (
              <p className="mt-1 text-sm text-amber-600">
                Weakest dimension: {report.weakest_dimension}
              </p>
            )}
            {report.summary && <p className="mt-2 text-sm">{report.summary}</p>}
            <div className="mt-3 flex items-center gap-2">
              <span className="text-xs text-neutral-500">Was this fair?</span>
              <button
                onClick={() => rate("fair")}
                disabled={fairnessSent !== null}
                className="rounded-lg border border-neutral-300 px-3 py-1 text-xs hover:border-neutral-500 disabled:opacity-50 dark:border-neutral-700"
              >
                Fair
              </button>
              <button
                onClick={() => rate("unfair")}
                disabled={fairnessSent !== null}
                className="rounded-lg border border-neutral-300 px-3 py-1 text-xs hover:border-neutral-500 disabled:opacity-50 dark:border-neutral-700"
              >
                Unfair
              </button>
              {fairnessSent && (
                <span className="text-xs text-green-600">Thanks — noted “{fairnessSent}”.</span>
              )}
            </div>
          </div>

          {report.questions.map((q) => (
            <div
              key={q.question_id}
              className="rounded-lg border border-neutral-200 p-4 dark:border-neutral-800"
            >
              <p className="font-medium">{q.question}</p>
              <p className="mt-1 text-sm text-neutral-500">Score: {q.score.toFixed(1)} / 5</p>

              <ul className="mt-3 flex flex-col gap-2">
                {q.dimensions.map((d) => (
                  <li key={d.key} className="text-sm">
                    <span className="font-medium">
                      {d.key}: {d.score}/5
                    </span>
                    {d.rationale && <span> — {d.rationale}</span>}
                    {d.evidence && (
                      <div className="mt-1 text-xs text-neutral-500">
                        <span
                          className={
                            d.evidence_valid
                              ? "mr-1 rounded bg-green-100 px-1 text-green-700 dark:bg-green-900 dark:text-green-200"
                              : "mr-1 rounded bg-red-100 px-1 text-red-700 dark:bg-red-900 dark:text-red-200"
                          }
                        >
                          {d.evidence_valid ? "evidence ✓" : "evidence ✗"}
                        </span>
                        “{d.evidence}”
                      </div>
                    )}
                  </li>
                ))}
              </ul>

              {q.model_answer && (
                <details className="mt-3 text-sm">
                  <summary className="cursor-pointer text-neutral-600 dark:text-neutral-400">
                    Model answer
                  </summary>
                  <p className="mt-2 whitespace-pre-wrap">{q.model_answer}</p>
                </details>
              )}
            </div>
          ))}
        </>
      )}
    </main>
  );
}
