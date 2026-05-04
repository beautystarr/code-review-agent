/**
 * Thin client for the v0.2 backend.
 *
 * Mirrors the wire types in api/models.py — keep these in sync if the
 * backend ProgressEvent / CompleteEvent shapes change.
 */

export const ALL_AGENTS = [
  "logic",
  "security",
  "performance",
  "style",
  "test",
] as const;

export type AgentName = (typeof ALL_AGENTS)[number];

export type Severity = "critical" | "warning" | "suggestion";

export type ProgressStatus = "running" | "completed" | "failed";

export interface ReviewIssue {
  severity: Severity;
  file: string;
  line: number;
  message: string;
  suggestion: string;
}

export interface ProgressEvent {
  agent_name: string;
  status: ProgressStatus;
  issues_count: number;
  duration_ms: number;
  error?: string | null;
}

export interface CompleteEvent {
  issues: ReviewIssue[];
  full_report: string;
  failed_agents: string[];
}

export interface ReviewRequest {
  /** Unified diff text. Mutually exclusive with github_pr_url. */
  diff?: string;
  /** Public GitHub PR URL. Mutually exclusive with diff. */
  github_pr_url?: string;
  agents?: AgentName[];
}

export interface ReviewResponse {
  task_id: string;
}

// Same-origin in dev (Vite proxy → :8000) and in prod (served behind
// the same host). Override for ad-hoc deploys via VITE_API_BASE.
const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export async function postReview(req: ReviewRequest): Promise<ReviewResponse> {
  const resp = await fetch(`${API_BASE}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(`POST /review ${resp.status}: ${detail || resp.statusText}`);
  }
  return (await resp.json()) as ReviewResponse;
}

export interface StreamHandlers {
  onProgress: (evt: ProgressEvent) => void;
  onComplete: (evt: CompleteEvent) => void;
  onError: (err: Event | Error) => void;
}

/**
 * Subscribe to /stream/{task_id}. Returns a closer the caller invokes
 * when unmounting or starting a new run. EventSource auto-reconnects on
 * transient drops, but we intentionally close on `complete` because the
 * server ends the response there.
 */
export function subscribeStream(
  taskId: string,
  handlers: StreamHandlers,
): () => void {
  const url = `${API_BASE}/stream/${encodeURIComponent(taskId)}`;
  const es = new EventSource(url);

  es.addEventListener("progress", (e) => {
    try {
      const data = JSON.parse((e as MessageEvent).data) as ProgressEvent;
      handlers.onProgress(data);
    } catch (err) {
      handlers.onError(err as Error);
    }
  });

  es.addEventListener("complete", (e) => {
    try {
      const data = JSON.parse((e as MessageEvent).data) as CompleteEvent;
      handlers.onComplete(data);
    } finally {
      es.close();
    }
  });

  es.addEventListener("error", (e) => {
    // Browsers fire `error` on normal stream end too. If readyState is
    // CLOSED and we already emitted complete, ignore; otherwise surface.
    if (es.readyState === EventSource.CLOSED) return;
    handlers.onError(e);
  });

  return () => es.close();
}
