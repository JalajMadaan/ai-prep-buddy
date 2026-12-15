// Minimal client for the study API. The /ask endpoint streams Server-Sent
// Events over a POST, so we read the response body manually (EventSource is
// GET-only).

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export type SSE = { event: string; data: Record<string, unknown> };

export type AskBody = {
  question: string;
  style: string;
  conversation_id?: string | null;
  topic_filter?: string[] | null;
};

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) throw new Error(`${path} failed (${res.status})`);
  return (await res.json()) as T;
}

export type QuizQuestion = {
  id: string;
  kind: string;
  text: string;
  options: string[];
  topic_ids: string[];
};
export type QuizToday = { quiz_session_id: string; questions: QuizQuestion[] };
export type AnswerResult = {
  correct: boolean;
  score: number;
  explanation: string;
  next_due_at: string;
};
export type SkillTopic = {
  topic_id: string;
  mastery: number;
  confidence: number;
  attempts: number;
};

export function getQuizToday(): Promise<QuizToday> {
  return jsonFetch<QuizToday>("/v1/quiz/today");
}

export function submitAnswer(body: {
  quiz_session_id: string;
  question_id: string;
  answer?: string;
  self_rating?: string | null;
}): Promise<AnswerResult> {
  return jsonFetch<AnswerResult>("/v1/quiz/answer", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function finishQuiz(
  sessionId: string,
): Promise<{ summary: { total: number; correct: number } }> {
  return jsonFetch(`/v1/quiz/sessions/${sessionId}/finish`, { method: "POST" });
}

export function getSkills(): Promise<{ topics: SkillTopic[]; readiness: Record<string, number> }> {
  return jsonFetch<{ topics: SkillTopic[]; readiness: Record<string, number> }>("/v1/skills");
}

// ---- Planner: profile, job posts, plans, readiness (M6) ----

export type ResumeProject = { name: string; tech: string[]; decisions: string; impact: string };
export type ResumeFacts = { skills?: string[]; projects?: ResumeProject[] };
export type ProfileView = {
  status: "empty" | "processing" | "ready";
  resume_facts: ResumeFacts;
  target_roles: string[];
};

export function uploadResume(file: File): Promise<{ status: string }> {
  // Multipart: let the browser set the boundary — don't use jsonFetch here.
  const form = new FormData();
  form.append("file", file);
  return fetch(`${API_BASE}/v1/profile/resume`, { method: "POST", body: form }).then((res) => {
    if (!res.ok) throw new Error(`Upload failed (${res.status})`);
    return res.json() as Promise<{ status: string }>;
  });
}

export function getProfile(): Promise<ProfileView> {
  return jsonFetch<ProfileView>("/v1/profile");
}

export type RequiredTopic = { topic_id: string; weight: number };
export type JobPostResult = {
  id: string;
  required_topics: RequiredTopic[];
  seniority: string;
  industry: string | null;
};

export function createJobPost(body: {
  text: string;
  company?: string;
  title?: string;
}): Promise<JobPostResult> {
  return jsonFetch<JobPostResult>("/v1/job-posts", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type PlanItem = {
  day: number;
  kind: "study" | "quiz" | "mock";
  topic_ids: string[];
  round: string | null;
};
export type PlanReadiness = {
  job?: { score: number; coverage: number; tested: number; total: number };
  rounds?: Record<string, number>;
};
export type PlanView = {
  plan_id: string;
  job_post_id: string | null;
  weeks: number;
  summary: string;
  items: PlanItem[];
  readiness: PlanReadiness;
  readiness_now?: { rounds: Record<string, number> };
};

export function createPlan(body: { job_post_id: string; weeks?: number }): Promise<PlanView> {
  return jsonFetch<PlanView>("/v1/plans", { method: "POST", body: JSON.stringify(body) });
}

export function getPlan(id: string): Promise<PlanView> {
  return jsonFetch<PlanView>(`/v1/plans/${id}`);
}

export type GapTopic = {
  topic_id: string;
  weight: number;
  status: "strong" | "weak" | "untested";
  mastery: number | null;
  confidence: number | null;
};
export type RoundReadiness = {
  score: number;
  coverage: number;
  tested: number;
  total: number;
  gaps: GapTopic[];
};

export function getJobReadiness(jobPostId: string): Promise<{ readiness: RoundReadiness }> {
  return jsonFetch<{ readiness: RoundReadiness }>(`/v1/readiness?job_post_id=${jobPostId}`);
}

// ---- Interview bot ----

export type CreateInterviewBody = {
  round: string;
  persona: string;
  planned_minutes: number;
  mode?: "chat" | "voice";
};
export type CreatedInterview = { session_id: string; first_message: string };

export function createInterview(body: CreateInterviewBody): Promise<CreatedInterview> {
  return jsonFetch<CreatedInterview>("/v1/interviews", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function endInterview(sessionId: string): Promise<{ status: string }> {
  return jsonFetch(`/v1/interviews/${sessionId}/end`, { method: "POST" });
}

// ---- Voice interview (M5) ----

export type VoiceToken = {
  token: string;
  url: string;
  room: string;
  identity: string;
  ttl_seconds: number;
};

export function getVoiceToken(sessionId: string): Promise<VoiceToken> {
  return jsonFetch<VoiceToken>("/v1/voice/token", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId }),
  });
}

// A turn streams SSE (token then done); we collect the full reply here since the
// interviewer line arrives as a single token. An Idempotency-Key makes retries safe.
export async function sendTurn(
  sessionId: string,
  text: string,
): Promise<{ reply: string; done: boolean }> {
  const res = await fetch(`${API_BASE}/v1/interviews/${sessionId}/turns`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify({ text }),
  });
  if (!res.ok || !res.body) throw new Error(`Turn failed (${res.status})`);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let reply = "";
  let done = false;
  let streamDone = false;
  while (!streamDone) {
    const chunk = await reader.read();
    streamDone = chunk.done;
    if (chunk.value) buffer += decoder.decode(chunk.value, { stream: true });
    let sep = buffer.indexOf("\n\n");
    while (sep !== -1) {
      const parsed = parseEvent(buffer.slice(0, sep));
      buffer = buffer.slice(sep + 2);
      if (parsed?.event === "token") reply += String(parsed.data.text ?? "");
      else if (parsed?.event === "done") done = Boolean(parsed.data.done);
      sep = buffer.indexOf("\n\n");
    }
  }
  return { reply, done };
}

export type ReportDimension = {
  key: string;
  weight: number;
  score: number;
  rationale: string;
  evidence: string;
  evidence_valid: boolean;
};
export type ReportQuestion = {
  question_id: string;
  question: string;
  score: number;
  summary: string;
  model_answer: string;
  dimensions: ReportDimension[];
};
export type InterviewReport = {
  session_id: string;
  judge_version: string;
  overall: number;
  weakest_dimension: string | null;
  summary: string;
  questions: ReportQuestion[];
};

// Scoring runs in a background worker; returns null (404) until the report exists.
export async function getReport(sessionId: string): Promise<InterviewReport | null> {
  const res = await fetch(`${API_BASE}/v1/interviews/${sessionId}/report`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Report failed (${res.status})`);
  return (await res.json()) as InterviewReport;
}

export function submitFeedback(body: {
  kind: string;
  rating: string;
  session_id?: string;
  comment?: string;
}): Promise<{ id: string }> {
  return jsonFetch<{ id: string }>("/v1/feedback", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

// ---- Admin: human grading (blind review queue) ----

export type GradingItem = { id: string; question: string; dimension: string; segment: string };
export type GradingStats = {
  items: number;
  graded_items: number;
  fully_graded_items: number;
  grades_by_grader: Record<string, number>;
};

export function getGradingQueue(grader: string, limit = 20): Promise<{ items: GradingItem[] }> {
  const q = new URLSearchParams({ grader, limit: String(limit) });
  return jsonFetch<{ items: GradingItem[] }>(`/v1/admin/grading/queue?${q}`);
}

export function submitGrade(itemId: string, grader: string, score: number): Promise<{ id: string }> {
  return jsonFetch<{ id: string }>(`/v1/admin/grading/items/${itemId}`, {
    method: "POST",
    body: JSON.stringify({ grader, score }),
  });
}

export function getGradingStats(): Promise<GradingStats> {
  return jsonFetch<GradingStats>("/v1/admin/grading/stats");
}

export type QualitySummary = {
  window_days: number;
  feedback: {
    fairness_total: number;
    fair_rate: number | null;
    followup_total: number;
    followup_bad_rate: number | null;
  };
  judge: { reports: number; mean_overall: number | null };
  review_queue: { items: number; graded_items: number; backlog: number; sample_rate: number };
};

export type VoiceLatencySummary = {
  count: number;
  target_ms: number | null;
  response_ms: { p50: number | null; p95: number | null; p99: number | null };
  stage_mean_ms: {
    eou_delay: number | null;
    transcription_delay: number | null;
    engine_ttft: number | null;
    tts_ttfb: number | null;
  };
  meets_target: boolean;
};

export function getVoiceLatencySummary(): Promise<VoiceLatencySummary> {
  return jsonFetch<VoiceLatencySummary>(`/v1/voice/latency/summary`);
}

export function getQualitySummary(days = 7): Promise<QualitySummary> {
  return jsonFetch<QualitySummary>(`/v1/quality/summary?days=${days}`);
}

export type DeleteDataResult = { status: string; resume_blob_deleted: boolean };

export async function deleteMyData(): Promise<DeleteDataResult> {
  const res = await fetch(`${API_BASE}/v1/me/data`, {
    method: "DELETE",
    credentials: "include", // send the session cookie so the server knows who to erase
  });
  if (!res.ok) throw new Error(`Delete failed (${res.status})`);
  return (await res.json()) as DeleteDataResult;
}

export async function createConversation(): Promise<string> {
  const res = await fetch(`${API_BASE}/v1/study/conversations`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  if (!res.ok) throw new Error(`Could not start a conversation (${res.status})`);
  const json = (await res.json()) as { id: string };
  return json.id;
}

function parseEvent(raw: string): SSE | null {
  let event = "message";
  let data = "";
  for (const line of raw.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data += line.slice(5).trim();
  }
  if (!data) return null;
  return { event, data: JSON.parse(data) as Record<string, unknown> };
}

export async function* askStudy(body: AskBody): AsyncGenerator<SSE> {
  const res = await fetch(`${API_BASE}/v1/study/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) throw new Error(`Ask failed (${res.status})`);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let streamDone = false;

  while (!streamDone) {
    const chunk = await reader.read();
    streamDone = chunk.done;
    if (chunk.value) buffer += decoder.decode(chunk.value, { stream: true });

    let sep = buffer.indexOf("\n\n");
    while (sep !== -1) {
      const parsed = parseEvent(buffer.slice(0, sep));
      buffer = buffer.slice(sep + 2);
      if (parsed) yield parsed;
      sep = buffer.indexOf("\n\n");
    }
  }
}
