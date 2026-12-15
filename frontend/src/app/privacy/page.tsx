"use client";

import { useState } from "react";

import { deleteMyData } from "@/lib/api";

export default function Privacy() {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onDelete() {
    if (busy) return;
    if (!confirm("Permanently delete all your data? This cannot be undone.")) return;
    setBusy(true);
    setError(null);
    try {
      const r = await deleteMyData();
      setDone(
        r.status === "deleted"
          ? "Your data has been deleted."
          : "No data was found for your account.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-6 p-6">
      <header>
        <h1 className="text-2xl font-semibold">Privacy &amp; your data</h1>
      </header>

      <section className="space-y-3 text-sm leading-relaxed text-neutral-700 dark:text-neutral-300">
        <p>AI Prep Buddy stores only what it needs to coach you:</p>
        <ul className="list-disc space-y-1 pl-5">
          <li>Your study questions and answers, and quiz/interview history.</li>
          <li>Your skill map (which topics you’re strong or weak on).</li>
          <li>
            If you upload a resume: the PDF and a <em>masked</em> extract of it. Personal
            details (email, phone, URLs) are stripped before anything is sent to a model,
            logged, or stored.
          </li>
          <li>Your prep plans and job-post analyses.</li>
        </ul>
        <p>
          We never store raw contact details, and knowledge-base answers come from a shared,
          non-personal corpus. Deleting your data removes everything above in one step.
        </p>
      </section>

      <section className="rounded-lg border border-red-200 p-4 dark:border-red-900/50">
        <h2 className="font-medium">Delete my data</h2>
        <p className="mt-1 text-sm text-neutral-500">
          Erases your account, history, skill map, resume, and plans. This cannot be undone.
        </p>
        <button
          type="button"
          onClick={onDelete}
          disabled={busy}
          className="mt-3 rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy ? "Deleting…" : "Delete my data"}
        </button>
        {done && <p className="mt-3 text-sm font-medium text-emerald-600">{done}</p>}
        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
      </section>
    </main>
  );
}
