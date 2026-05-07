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
  "impact",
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
  /** Optional commit message; injected into Agent prompts (v0.4). */
  commit_message?: string;
  /** Milvus collection name from POST /index. Required when use_rag=true. */
  repo_index_id?: string;
  /** When true, the backend builds a ReviewContext from repo_index_id. */
  use_rag?: boolean;
}

export interface ReviewResponse {
  task_id: string;
  /** True when retrieval actually returned chunks (v0.4). */
  rag_active?: boolean;
}

export type IndexJobStatus = "pending" | "running" | "completed" | "failed";

export interface IndexRequest {
  repo_path: string;
  collection_name?: string;
}

export interface IndexResponse {
  index_id: string;
  collection_name: string;
  status: IndexJobStatus;
}

export interface IndexStatusResponse {
  index_id: string;
  collection_name: string;
  status: IndexJobStatus;
  files_scanned: number;
  files_chunked: number;
  chunks_indexed: number;
  error?: string | null;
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

export interface CollectionInfo {
  collection_name: string;
  chunk_count: number;
}

export interface CollectionsResponse {
  collections: CollectionInfo[];
}

export async function getCollections(): Promise<CollectionsResponse> {
  const resp = await fetch(`${API_BASE}/index/collections`);
  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(
      `GET /index/collections ${resp.status}: ${detail || resp.statusText}`,
    );
  }
  return (await resp.json()) as CollectionsResponse;
}

export async function postIndex(req: IndexRequest): Promise<IndexResponse> {
  const resp = await fetch(`${API_BASE}/index`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(`POST /index ${resp.status}: ${detail || resp.statusText}`);
  }
  return (await resp.json()) as IndexResponse;
}

export async function getIndexStatus(
  indexId: string,
): Promise<IndexStatusResponse> {
  const resp = await fetch(
    `${API_BASE}/index/${encodeURIComponent(indexId)}/status`,
  );
  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(
      `GET /index/${indexId}/status ${resp.status}: ${detail || resp.statusText}`,
    );
  }
  return (await resp.json()) as IndexStatusResponse;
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
