import type { AgentName, ProgressStatus } from "@/lib/api";
import { ALL_AGENTS } from "@/lib/api";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "./ui";

export type AgentUiStatus = ProgressStatus | "idle";

export interface AgentRuntimeState {
  status: AgentUiStatus;
  issues_count: number;
  duration_ms: number;
  error?: string | null;
}

const AGENT_LABELS: Record<AgentName, string> = {
  logic: "Logic",
  security: "Security",
  performance: "Performance",
  style: "Style",
  test: "Test",
  impact: "Impact",
};

const STATUS_LABEL: Record<AgentUiStatus, string> = {
  idle: "Idle",
  running: "Running…",
  completed: "Done",
  failed: "Failed",
};

const STATUS_TONE = {
  idle: "neutral",
  running: "info",
  completed: "success",
  failed: "danger",
} as const;

interface AgentBoardProps {
  agents: AgentName[];
  states: Record<string, AgentRuntimeState>;
}

export function AgentBoard({ agents, states }: AgentBoardProps) {
  const display = agents.length > 0 ? agents : (ALL_AGENTS as readonly AgentName[]);

  return (
    <Card className="h-full">
      <CardHeader>
        <CardTitle>Agents</CardTitle>
        <p className="text-xs text-slate-400">
          One card per agent. Status updates as SSE progress events arrive.
        </p>
      </CardHeader>
      <CardContent>
        <ul className="grid grid-cols-1 gap-2">
          {display.map((agent) => {
            const state: AgentRuntimeState = states[agent] ?? {
              status: "idle",
              issues_count: 0,
              duration_ms: 0,
            };
            return (
              <li
                key={agent}
                className="flex items-center justify-between rounded-md border border-slate-800 bg-slate-950/60 px-3 py-2"
              >
                <div className="flex flex-col">
                  <span className="text-sm font-medium text-slate-100">
                    {AGENT_LABELS[agent]}
                  </span>
                  <span className="text-xs text-slate-500">
                    {state.status === "completed"
                      ? `${state.issues_count} issue${state.issues_count === 1 ? "" : "s"} · ${state.duration_ms} ms`
                      : state.status === "failed"
                        ? (state.error ?? "agent failed")
                        : state.status === "running"
                          ? "in flight"
                          : "waiting"}
                  </span>
                </div>
                <Badge tone={STATUS_TONE[state.status]}>
                  {STATUS_LABEL[state.status]}
                </Badge>
              </li>
            );
          })}
        </ul>
      </CardContent>
    </Card>
  );
}
