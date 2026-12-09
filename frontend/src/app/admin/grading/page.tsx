"use client";

import { useState } from "react";

import {
  getGradingQueue,
  getGradingStats,
  submitGrade,
  type GradingItem,
  type GradingStats,
} from "@/lib/api";

const SCORES = [1, 2, 3, 4, 5] as const;

export default function GradingPage() {
  const [grader, setGrader] = useState("");
  const [items, setItems] = useState<GradingItem[]>([]);
  const [index, setIndex] = useState(0);
  const [stats, setStats] = useState<GradingStats | null>(null);
  const [started, setStarted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const current: GradingItem | null = items[index] ?? null;

  async function loadQueue() {
    const name = grader.trim();
    if (!name) return;
    setBusy(true);
    setError(null);
    try {
      const [queue, s] = await Promise.all([getGradingQueue(name, 20), getGradingStats()]);
      setItems(queue.items);
      setIndex(0);
      setStats(s);
      setStarted(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load queue");
    } finally {
      setBusy(false);
    }
  }

  async function grade(score: number) {
    if (!current || busy) return;
    setBusy(true);
    setError(null);
    try {
      await submitGrade(current.id, grader.trim(), score);
      if (index + 1 < items.length) {
        setIndex(index + 1);
      } else {
        // Local batch done — refetch the next batch + refreshed stats.
        const [queue, s] = await Promise.all([getGradingQueue(grader.trim(), 20), getGradingStats()]);
        setItems(queue.items);
        setIndex(0);
        setStats(s);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to submit grade");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">Grade answers</h1>
      <p className="text-sm text-neutral-500">
        Score each answer 1–5 for the named dimension. You never see the model&apos;s score — grade
        independently.
      </p>
      {error && <p className="text-sm text-red-600">{error}</p>}

      {!started && (
        <div className="flex items-end gap-2">
          <label className="flex flex-col gap-1 text-sm">
            Your name (grader)
            <input
              value={grader}
              onChange={(e) => setGrader(e.target.value)}
              placeholder="e.g. jalaj"
              className="rounded-lg border border-neutral-300 p-2 dark:border-neutral-700 dark:bg-neutral-900"
            />
          </label>
          <button
            onClick={loadQueue}
            disabled={busy || !grader.trim()}
            className="rounded-lg bg-neutral-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50 dark:bg-white dark:text-neutral-900"
          >
            {busy ? "Loading…" : "Start grading"}
          </button>
        </div>
      )}

      {stats && (
        <p className="text-xs text-neutral-500">
          {stats.items} items · {stats.graded_items} with ≥1 grade · {stats.fully_graded_items} with
          ≥2 graders
        </p>
      )}

      {started && !current && (
        <div className="rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
          <p className="font-medium">All caught up — nothing left in your queue.</p>
        </div>
      )}

      {current && (
        <div className="flex flex-col gap-3 rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
          <p className="text-xs uppercase tracking-wide text-neutral-500">
            Dimension: {current.dimension}
          </p>
          <p className="font-medium">{current.question}</p>
          <blockquote className="border-l-2 border-neutral-300 pl-3 text-sm whitespace-pre-wrap dark:border-neutral-700">
            {current.segment}
          </blockquote>
          <div className="flex flex-wrap gap-2">
            {SCORES.map((s) => (
              <button
                key={s}
                onClick={() => grade(s)}
                disabled={busy}
                className="h-10 w-10 rounded-lg border border-neutral-300 text-sm hover:border-neutral-500 disabled:opacity-50 dark:border-neutral-700"
              >
                {s}
              </button>
            ))}
          </div>
          <p className="text-xs text-neutral-400">1 = weak · 3 = partial · 5 = excellent</p>
        </div>
      )}
    </main>
  );
}
