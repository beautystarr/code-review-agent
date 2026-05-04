import { useCallback, useEffect, useRef, useState } from "react";
import { AgentBoard, type AgentRuntimeState } from "./components/AgentBoard";
import { CodeInput, type InputMode } from "./components/CodeInput";
import { ReportView } from "./components/ReportView";
import {
  ALL_AGENTS,
  type AgentName,
  type CompleteEvent,
  type ProgressEvent,
  type ReviewIssue,
  type ReviewRequest,
  postReview,
  subscribeStream,
} from "./lib/api";

const SAMPLE = `diff --git a/app/calculator.py b/app/calculator.py
index 1111111..2222222 100644
--- a/app/calculator.py
+++ b/app/calculator.py
@@ -1,5 +1,8 @@
 def add(a, b):
     return a + b

-def divide(a, b):
-    return a / b
+def divide(a, b):
+    if b == 0:
+        raise ValueError("division by zero")
+    return a / b
+
`;

const SELECTED_AGENTS: AgentName[] = [...ALL_AGENTS];

function freshAgentStates(): Record<string, AgentRuntimeState> {
  const out: Record<string, AgentRuntimeState> = {};
  for (const a of SELECTED_AGENTS) {
    out[a] = { status: "idle", issues_count: 0, duration_ms: 0 };
  }
  return out;
}

export default function App() {
  const [inputMode, setInputMode] = useState<InputMode>("diff");
  const [diff, setDiff] = useState<string>(SAMPLE);
  const [prUrl, setPrUrl] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [agentStates, setAgentStates] = useState<
    Record<string, AgentRuntimeState>
  >(() => freshAgentStates());
  const [issues, setIssues] = useState<ReviewIssue[] | null>(null);
  const [fullReport, setFullReport] = useState<string | null>(null);
  const [failedAgents, setFailedAgents] = useState<string[]>([]);

  // Track the active EventSource so a re-submit (or unmount) tears the
  // old one down before opening a new one.
  const closerRef = useRef<(() => void) | null>(null);
  useEffect(
    () => () => {
      closerRef.current?.();
    },
    [],
  );

  const handleProgress = useCallback((evt: ProgressEvent) => {
    setAgentStates((prev) => ({
      ...prev,
      [evt.agent_name]: {
        status: evt.status,
        issues_count: evt.issues_count,
        duration_ms: evt.duration_ms,
        error: evt.error ?? null,
      },
    }));
  }, []);

  const handleComplete = useCallback((evt: CompleteEvent) => {
    setIssues(evt.issues);
    setFullReport(evt.full_report);
    setFailedAgents(evt.failed_agents);
    setBusy(false);
  }, []);

  const handleStreamError = useCallback((err: Event | Error) => {
    const msg =
      err instanceof Error ? err.message : "SSE stream error (connection lost)";
    setError(msg);
    setBusy(false);
  }, []);

  const onSubmit = useCallback(async () => {
    setError(null);
    setIssues(null);
    setFullReport(null);
    setFailedAgents([]);
    setAgentStates(freshAgentStates());
    setBusy(true);

    closerRef.current?.();
    closerRef.current = null;

    try {
      const body: ReviewRequest =
        inputMode === "diff"
          ? { diff, agents: SELECTED_AGENTS }
          : { github_pr_url: prUrl.trim(), agents: SELECTED_AGENTS };

      const { task_id } = await postReview(body);
      closerRef.current = subscribeStream(task_id, {
        onProgress: handleProgress,
        onComplete: handleComplete,
        onError: handleStreamError,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }, [
    inputMode,
    diff,
    prUrl,
    handleProgress,
    handleComplete,
    handleStreamError,
  ]);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 px-6 py-4">
        <h1 className="text-lg font-semibold">Code Review MAS</h1>
        <p className="text-xs text-slate-400">
          Multi-agent code review · v0.3 · diff text or GitHub PR URL · 5 agents
          in parallel via SSE
        </p>
      </header>

      <main className="mx-auto flex max-w-7xl flex-col gap-4 p-6">
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <CodeInput
              inputMode={inputMode}
              onInputModeChange={setInputMode}
              diff={diff}
              onDiffChange={setDiff}
              prUrl={prUrl}
              onPrUrlChange={setPrUrl}
              onSubmit={onSubmit}
              busy={busy}
              error={error}
            />
          </div>
          <div>
            <AgentBoard agents={SELECTED_AGENTS} states={agentStates} />
          </div>
        </div>

        <ReportView
          issues={issues}
          fullReport={fullReport}
          failedAgents={failedAgents}
        />
      </main>
    </div>
  );
}
