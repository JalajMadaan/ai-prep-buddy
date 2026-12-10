"use client";

import { useEffect, useState } from "react";

import { getVoiceLatencySummary, type VoiceLatencySummary } from "@/lib/api";

const ms = (v: number | null) => (v === null ? "—" : `${v} ms`);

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

export default function VoiceLatencyPage() {
  const [data, setData] = useState<VoiceLatencySummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getVoiceLatencySummary()
      .then(setData)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, []);

  const targetMs = data?.target_ms ?? 1500;

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">Voice latency</h1>
      <p className="text-sm text-neutral-500">
        End of speech → first audio over the last {data?.count ?? 0} turns. Target p95 &lt;{" "}
        {targetMs} ms.
      </p>
      {error && <p className="text-sm text-red-600">{error}</p>}
      {!data && !error && <p className="text-sm text-neutral-500">Loading…</p>}

      {data && data.count === 0 && (
        <p className="text-sm text-neutral-500">No turns recorded yet — run a voice interview.</p>
      )}

      {data && data.count > 0 && (
        <>
          <div className="grid grid-cols-3 gap-3">
            <Card label="p50" value={ms(data.response_ms.p50)} />
            <Card
              label="p95"
              value={ms(data.response_ms.p95)}
              sub={data.meets_target ? "within target" : "over target"}
              bad={!data.meets_target}
            />
            <Card label="p99" value={ms(data.response_ms.p99)} />
          </div>
          <h2 className="mt-2 text-sm font-semibold text-neutral-500">Where the time goes (mean)</h2>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Card label="EOU delay" value={ms(data.stage_mean_ms.eou_delay)} />
            <Card label="Transcription" value={ms(data.stage_mean_ms.transcription_delay)} />
            <Card label="Engine TTFT" value={ms(data.stage_mean_ms.engine_ttft)} />
            <Card label="TTS TTFB" value={ms(data.stage_mean_ms.tts_ttfb)} />
          </div>
        </>
      )}
    </main>
  );
}
