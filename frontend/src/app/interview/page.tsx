"use client";

import Link from "next/link";
import { useState } from "react";

import { createInterview, endInterview, sendTurn } from "@/lib/api";

const ROUNDS = [
  { value: "genai_system_design", label: "GenAI system design" },
  { value: "ml_fundamentals", label: "ML / NLP fundamentals" },
  { value: "project_deep_dive", label: "Project deep-dive" },
  { value: "behavioural", label: "Behavioural" },
] as const;

const PERSONAS = [
  { value: "strict", label: "Strict (big-tech)" },
  { value: "cto", label: "Pragmatic CTO" },
  { value: "friendly", label: "Friendly HM" },
] as const;

type Msg = { speaker: "interviewer" | "candidate"; text: string };

export default function InterviewPage() {
  const [round, setRound] = useState<string>(ROUNDS[0].value);
  const [persona, setPersona] = useState<string>(PERSONAS[0].value);
  const [minutes, setMinutes] = useState(20);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [finished, setFinished] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const res = await createInterview({ round, persona, planned_minutes: minutes });
      setSessionId(res.session_id);
      setMessages([{ speaker: "interviewer", text: res.first_message }]);
      setFinished(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the interview");
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    const text = input.trim();
    if (!sessionId || !text || busy || finished) return;
    setBusy(true);
    setError(null);
    setInput("");
    setMessages((m) => [...m, { speaker: "candidate", text }]);
    try {
      const { reply, done } = await sendTurn(sessionId, text);
      setMessages((m) => [...m, { speaker: "interviewer", text: reply }]);
      if (done) setFinished(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to send");
    } finally {
      setBusy(false);
    }
  }

  async function end() {
    if (!sessionId || busy) return;
    setBusy(true);
    try {
      await endInterview(sessionId);
      setFinished(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to end");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">Mock interview</h1>
      {error && <p className="text-sm text-red-600">{error}</p>}

      {!sessionId && (
        <div className="flex flex-col gap-3 rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
          <label className="flex flex-col gap-1 text-sm">
            Round
            <select
              value={round}
              onChange={(e) => setRound(e.target.value)}
              className="rounded-lg border border-neutral-300 p-2 dark:border-neutral-700 dark:bg-neutral-900"
            >
              {ROUNDS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Interviewer
            <select
              value={persona}
              onChange={(e) => setPersona(e.target.value)}
              className="rounded-lg border border-neutral-300 p-2 dark:border-neutral-700 dark:bg-neutral-900"
            >
              {PERSONAS.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Minutes
            <input
              type="number"
              min={5}
              max={60}
              value={minutes}
              onChange={(e) => setMinutes(Number(e.target.value))}
              className="w-24 rounded-lg border border-neutral-300 p-2 dark:border-neutral-700 dark:bg-neutral-900"
            />
          </label>
          <button
            onClick={start}
            disabled={busy}
            className="w-fit rounded-lg bg-neutral-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50 dark:bg-white dark:text-neutral-900"
          >
            {busy ? "Starting…" : "Start interview"}
          </button>
        </div>
      )}

      {sessionId && (
        <>
          <div className="flex flex-col gap-3">
            {messages.map((m, i) => (
              <div
                key={i}
                className={
                  m.speaker === "interviewer"
                    ? "self-start rounded-lg border border-neutral-200 bg-neutral-50 p-3 text-sm dark:border-neutral-800 dark:bg-neutral-900"
                    : "self-end rounded-lg bg-neutral-900 p-3 text-sm text-white dark:bg-white dark:text-neutral-900"
                }
              >
                <span className="mb-1 block text-xs opacity-60">
                  {m.speaker === "interviewer" ? "Interviewer" : "You"}
                </span>
                {m.text}
              </div>
            ))}
            {busy && <p className="text-xs text-neutral-500">…</p>}
          </div>

          {!finished && (
            <div className="flex flex-col gap-2">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
                }}
                rows={3}
                placeholder="Type your answer… (Ctrl/Cmd+Enter to send)"
                className="w-full rounded-lg border border-neutral-300 p-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
              />
              <div className="flex gap-2">
                <button
                  onClick={send}
                  disabled={busy || !input.trim()}
                  className="rounded-lg bg-neutral-900 px-4 py-2 text-sm text-white disabled:opacity-50 dark:bg-white dark:text-neutral-900"
                >
                  Send
                </button>
                <button
                  onClick={end}
                  disabled={busy}
                  className="rounded-lg border border-neutral-300 px-4 py-2 text-sm hover:border-neutral-500 disabled:opacity-50 dark:border-neutral-700"
                >
                  End interview
                </button>
              </div>
            </div>
          )}

          {finished && (
            <div className="rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
              <p className="font-medium">Interview finished.</p>
              <p className="mt-1 text-sm text-neutral-500">
                Scoring runs in the background. Open the report once it&apos;s ready.
              </p>
              <Link
                href={`/interview/report/${sessionId}`}
                className="mt-3 inline-block rounded-lg bg-neutral-900 px-4 py-2 text-sm text-white dark:bg-white dark:text-neutral-900"
              >
                View report
              </Link>
            </div>
          )}
        </>
      )}
    </main>
  );
}
