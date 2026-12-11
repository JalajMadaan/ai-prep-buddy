"use client";

import { type ChangeEvent, type ReactNode, useCallback, useEffect, useState } from "react";

import {
  createJobPost,
  createPlan,
  getJobReadiness,
  getProfile,
  type JobPostResult,
  type PlanView,
  type ProfileView,
  type RoundReadiness,
  uploadResume,
} from "@/lib/api";

export default function PlannerPage() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 p-6">
      <header>
        <h1 className="text-2xl font-semibold">Prep planner</h1>
        <p className="text-sm text-neutral-500">
          Upload your resume, paste a target job, and generate a study plan.
        </p>
      </header>
      <ProfileCard />
      <PlannerFlow />
    </main>
  );
}

// ---------- Profile ----------

function ProfileCard() {
  const [profile, setProfile] = useState<ProfileView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const load = useCallback(() => {
    getProfile()
      .then(setProfile)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load profile"));
  }, []);

  useEffect(() => load(), [load]);

  // Poll while the worker parses the resume.
  useEffect(() => {
    if (profile?.status !== "processing") return;
    const t = setTimeout(load, 2500);
    return () => clearTimeout(t);
  }, [profile, load]);

  async function onFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      await uploadResume(file);
      setProfile((p) => (p ? { ...p, status: "processing" } : p));
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  const facts = profile?.resume_facts ?? {};
  return (
    <Card title="1 · Your resume">
      <label className="inline-block cursor-pointer rounded-lg bg-neutral-900 px-4 py-2 text-sm font-medium text-white dark:bg-white dark:text-neutral-900">
        {uploading ? "Uploading…" : "Upload PDF"}
        <input type="file" accept="application/pdf" className="hidden" onChange={onFile} />
      </label>
      {profile && <StatusPill status={profile.status} />}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {facts.skills && facts.skills.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {facts.skills.map((s) => (
            <span
              key={s}
              className="rounded-full border border-neutral-300 px-2 py-0.5 text-xs dark:border-neutral-700"
            >
              {s}
            </span>
          ))}
        </div>
      )}
      {facts.projects?.map((p) => (
        <div key={p.name} className="rounded border border-neutral-200 p-2 text-sm dark:border-neutral-800">
          <p className="font-medium">{p.name}</p>
          {p.tech?.length > 0 && (
            <p className="font-mono text-xs text-neutral-500">{p.tech.join(", ")}</p>
          )}
          {p.impact && <p className="text-xs text-neutral-500">{p.impact}</p>}
        </div>
      ))}
    </Card>
  );
}

function StatusPill({ status }: { status: ProfileView["status"] }) {
  const color =
    status === "ready"
      ? "bg-green-100 text-green-700"
      : status === "processing"
        ? "bg-amber-100 text-amber-700"
        : "bg-neutral-100 text-neutral-600";
  const label =
    status === "ready" ? "Parsed" : status === "processing" ? "Parsing…" : "No resume yet";
  return <span className={`ml-3 rounded-full px-2 py-0.5 text-xs ${color}`}>{label}</span>;
}

// ---------- Job post + plan ----------

function PlannerFlow() {
  const [company, setCompany] = useState("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [job, setJob] = useState<JobPostResult | null>(null);
  const [analyzing, setAnalyzing] = useState(false);

  const [weeks, setWeeks] = useState(4);
  const [plan, setPlan] = useState<PlanView | null>(null);
  const [gap, setGap] = useState<RoundReadiness | null>(null);
  const [planning, setPlanning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onAnalyze() {
    if (!text.trim() || analyzing) return;
    setAnalyzing(true);
    setError(null);
    setPlan(null);
    setGap(null);
    try {
      const result = await createJobPost({ text, company: company || undefined, title: title || undefined });
      setJob(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not analyze job post");
    } finally {
      setAnalyzing(false);
    }
  }

  async function onPlan() {
    if (!job || planning) return;
    setPlanning(true);
    setError(null);
    try {
      const [p, g] = await Promise.all([
        createPlan({ job_post_id: job.id, weeks }),
        getJobReadiness(job.id),
      ]);
      setPlan(p);
      setGap(g.readiness);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate plan");
    } finally {
      setPlanning(false);
    }
  }

  return (
    <>
      <Card title="2 · Target job">
        <div className="flex gap-2">
          <input
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            placeholder="Company (optional)"
            className="flex-1 rounded-lg border border-neutral-300 bg-white p-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
          />
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Title (optional)"
            className="flex-1 rounded-lg border border-neutral-300 bg-white p-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
          />
        </div>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Paste the job description…"
          rows={6}
          className="w-full resize-none rounded-lg border border-neutral-300 bg-white p-3 text-sm outline-none focus:border-neutral-500 dark:border-neutral-700 dark:bg-neutral-900"
        />
        <button
          onClick={onAnalyze}
          disabled={analyzing || !text.trim()}
          className="self-start rounded-lg bg-neutral-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50 dark:bg-white dark:text-neutral-900"
        >
          {analyzing ? "Analyzing…" : "Analyze job"}
        </button>
        {job && (
          <div className="flex flex-col gap-2">
            <p className="text-xs text-neutral-500">
              Seniority: <b>{job.seniority}</b>
              {job.industry && (
                <>
                  {" · "}Industry: <b>{job.industry}</b>
                </>
              )}
            </p>
            {job.required_topics.map((t) => (
              <WeightBar key={t.topic_id} label={t.topic_id} weight={t.weight} />
            ))}
          </div>
        )}
      </Card>

      <Card title="3 · Study plan">
        <div className="flex items-center gap-2">
          <label className="text-sm text-neutral-500">Weeks</label>
          <input
            type="number"
            min={1}
            max={12}
            value={weeks}
            onChange={(e) => setWeeks(Number(e.target.value))}
            className="w-20 rounded-lg border border-neutral-300 bg-white p-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
          />
          <button
            onClick={onPlan}
            disabled={!job || planning}
            className="rounded-lg bg-neutral-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50 dark:bg-white dark:text-neutral-900"
          >
            {planning ? "Planning…" : "Generate plan"}
          </button>
          {!job && <span className="text-xs text-neutral-400">Analyze a job first.</span>}
        </div>
        {error && <p className="text-sm text-red-600">{error}</p>}
        {plan && <PlanDetails plan={plan} gap={gap} />}
      </Card>
    </>
  );
}

function PlanDetails({ plan, gap }: { plan: PlanView; gap: RoundReadiness | null }) {
  const byWeek = new Map<number, PlanView["items"]>();
  for (const it of plan.items) {
    const week = Math.ceil(it.day / 7);
    const arr = byWeek.get(week) ?? [];
    arr.push(it);
    byWeek.set(week, arr);
  }
  const jobScore = plan.readiness.job?.score ?? 0;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm leading-relaxed">{plan.summary}</p>
      <p className="text-sm">
        Readiness for this role: <b>{Math.round(jobScore * 100)}%</b>
      </p>
      {gap && (
        <p className="text-xs text-neutral-500">
          {gap.gaps.filter((g) => g.status === "strong").length} strong ·{" "}
          {gap.gaps.filter((g) => g.status === "weak").length} weak ·{" "}
          {gap.gaps.filter((g) => g.status === "untested").length} untested
        </p>
      )}
      {[...byWeek.entries()].map(([week, items]) => (
        <div key={week} className="rounded border border-neutral-200 p-2 dark:border-neutral-800">
          <p className="mb-1 text-xs font-semibold uppercase text-neutral-500">Week {week}</p>
          <ul className="flex flex-col gap-1 text-sm">
            {items.map((it, i) => (
              <li key={i} className="flex items-center gap-2">
                <KindTag kind={it.kind} />
                <span className="font-mono text-xs text-neutral-600 dark:text-neutral-300">
                  {it.round ?? it.topic_ids.join(", ")}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function KindTag({ kind }: { kind: PlanView["items"][number]["kind"] }) {
  const color =
    kind === "mock"
      ? "bg-purple-100 text-purple-700"
      : kind === "study"
        ? "bg-blue-100 text-blue-700"
        : "bg-neutral-100 text-neutral-600";
  return <span className={`w-14 rounded px-1.5 py-0.5 text-center text-xs ${color}`}>{kind}</span>;
}

function WeightBar({ label, weight }: { label: string; weight: number }) {
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs">
        <span className="font-mono">{label}</span>
        <span className="text-neutral-500">{Math.round(weight * 100)}%</span>
      </div>
      <div className="h-2 w-full rounded bg-neutral-200 dark:bg-neutral-800">
        <div
          className="h-2 rounded bg-neutral-900 dark:bg-white"
          style={{ width: `${Math.round(weight * 100)}%` }}
        />
      </div>
    </div>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3 rounded-lg border border-neutral-200 p-4 dark:border-neutral-800">
      <h2 className="text-lg font-medium">{title}</h2>
      {children}
    </section>
  );
}
