"use client";

import "@livekit/components-styles";

import {
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  useLocalParticipant,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import Link from "next/link";
import { useState } from "react";

import { createInterview, endInterview, getVoiceToken, type VoiceToken } from "@/lib/api";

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

// AgentState -> a friendly label for the status pill.
const STATE_LABEL: Record<string, string> = {
  connecting: "Connecting…",
  initializing: "Warming up…",
  listening: "Listening",
  thinking: "Thinking…",
  speaking: "Speaking",
  disconnected: "Disconnected",
};

/** Live captions + agent status. Must render inside <LiveKitRoom> (needs context). */
function VoiceConversation() {
  const { state } = useVoiceAssistant();
  const { localParticipant } = useLocalParticipant();
  const transcriptions = useTranscriptions();
  const micOn = localParticipant.isMicrophoneEnabled;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <span className="rounded-full bg-neutral-100 px-3 py-1 text-sm dark:bg-neutral-800">
          {STATE_LABEL[state] ?? state}
        </span>
        <button
          type="button"
          onClick={() => void localParticipant.setMicrophoneEnabled(!micOn)}
          className="rounded-md border border-neutral-300 px-3 py-1 text-sm dark:border-neutral-700"
        >
          {micOn ? "Mute mic" : "Unmute mic"}
        </button>
      </div>

      <div className="flex max-h-[55vh] flex-col gap-2 overflow-y-auto rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
        {transcriptions.length === 0 && (
          <p className="text-sm text-neutral-500">
            Say hello when you&apos;re ready — the interviewer will begin.
          </p>
        )}
        {transcriptions.map((t, i) => {
          const isYou = t.participantInfo.identity === localParticipant.identity;
          return (
            <div key={`${t.participantInfo.identity}-${i}`} className="text-sm">
              <span className="font-semibold text-neutral-500">
                {isYou ? "You" : "Interviewer"}:{" "}
              </span>
              <span>{t.text}</span>
            </div>
          );
        })}
      </div>

      {/* Browsers block autoplay until a user gesture; this unlocks agent audio. */}
      <StartAudio label="Click to enable audio" className="text-sm text-blue-600 underline" />
    </div>
  );
}

export default function VoicePage() {
  const [round, setRound] = useState<string>(ROUNDS[0].value);
  const [persona, setPersona] = useState<string>(PERSONAS[0].value);
  const [minutes, setMinutes] = useState(15);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [creds, setCreds] = useState<VoiceToken | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const interview = await createInterview({ round, persona, planned_minutes: minutes });
      setSessionId(interview.session_id);
      setCreds(await getVoiceToken(interview.session_id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the voice interview");
    } finally {
      setBusy(false);
    }
  }

  async function leave() {
    const id = sessionId;
    setCreds(null);
    setSessionId(null);
    if (id) {
      try {
        await endInterview(id);
      } catch {
        // best-effort: the interview will time out server-side anyway
      }
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-4 p-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Voice mock interview</h1>
        <Link href="/interview" className="text-sm text-blue-600 underline">
          Switch to chat
        </Link>
      </div>

      {error && <p className="text-sm text-red-600">{error}</p>}

      {!creds && (
        <div className="flex flex-col gap-4 rounded-lg border border-neutral-200 p-5 dark:border-neutral-800">
          <label className="flex flex-col gap-1 text-sm">
            Round
            <select
              value={round}
              onChange={(e) => setRound(e.target.value)}
              className="rounded-md border border-neutral-300 p-2 dark:border-neutral-700 dark:bg-neutral-900"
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
              className="rounded-md border border-neutral-300 p-2 dark:border-neutral-700 dark:bg-neutral-900"
            >
              {PERSONAS.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Planned minutes
            <input
              type="number"
              min={5}
              max={45}
              value={minutes}
              onChange={(e) => setMinutes(Number(e.target.value))}
              className="rounded-md border border-neutral-300 p-2 dark:border-neutral-700 dark:bg-neutral-900"
            />
          </label>
          <button
            type="button"
            onClick={() => void start()}
            disabled={busy}
            className="rounded-md bg-blue-600 px-4 py-2 text-white disabled:opacity-50"
          >
            {busy ? "Starting…" : "Start voice interview"}
          </button>
          <p className="text-xs text-neutral-500">
            Uses your microphone. Allow access when prompted.
          </p>
        </div>
      )}

      {creds && (
        <div data-lk-theme="default" className="flex flex-col gap-4">
          <LiveKitRoom
            token={creds.token}
            serverUrl={creds.url}
            connect={true}
            audio={true}
            video={false}
            onDisconnected={() => void leave()}
          >
            <RoomAudioRenderer />
            <VoiceConversation />
          </LiveKitRoom>
          <button
            type="button"
            onClick={() => void leave()}
            className="self-start rounded-md border border-red-300 px-4 py-2 text-sm text-red-600 dark:border-red-800"
          >
            End interview
          </button>
        </div>
      )}
    </main>
  );
}
