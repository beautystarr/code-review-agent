import type { ReviewIssue, Severity } from "@/lib/api";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "./ui";

interface ReportViewProps {
  issues: ReviewIssue[] | null;
  fullReport: string | null;
  failedAgents: string[];
}

// Severity ordering / colour. Backend Aggregator already sorts; we
// just group for display and trust its ordering inside each bucket.
const SEVERITY_ORDER: Severity[] = ["critical", "warning", "suggestion"];

const SEVERITY_TONE = {
  critical: "danger",
  warning: "warning",
  suggestion: "info",
} as const;

const SEVERITY_LABEL: Record<Severity, string> = {
  critical: "Critical",
  warning: "Warning",
  suggestion: "Suggestion",
};

export function ReportView({
  issues,
  fullReport,
  failedAgents,
}: ReportViewProps) {
  if (issues === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Report</CardTitle>
          <p className="text-xs text-slate-400">
            Submit a diff above to see aggregated findings here.
          </p>
        </CardHeader>
      </Card>
    );
  }

  const byBucket = SEVERITY_ORDER.map((sev) => ({
    severity: sev,
    items: issues.filter((i) => i.severity === sev),
  }));

  return (
    <Card>
      <CardHeader>
        <CardTitle>Report</CardTitle>
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
          <span>{issues.length} total issue{issues.length === 1 ? "" : "s"}</span>
          {failedAgents.length > 0 ? (
            <Badge tone="danger">
              {failedAgents.length} agent
              {failedAgents.length === 1 ? "" : "s"} failed:{" "}
              {failedAgents.join(", ")}
            </Badge>
          ) : null}
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        {byBucket.map(({ severity, items }) =>
          items.length === 0 ? null : (
            <section key={severity} className="flex flex-col gap-2">
              <div className="flex items-center gap-2">
                <Badge tone={SEVERITY_TONE[severity]}>
                  {SEVERITY_LABEL[severity]}
                </Badge>
                <span className="text-xs text-slate-500">
                  {items.length} finding{items.length === 1 ? "" : "s"}
                </span>
              </div>
              <ul className="flex flex-col gap-2">
                {items.map((issue, idx) => (
                  <li
                    key={`${issue.file}:${issue.line}:${idx}`}
                    className="rounded-md border border-slate-800 bg-slate-950/60 p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <code className="text-xs text-slate-400">
                        {issue.file}:{issue.line}
                      </code>
                    </div>
                    <p className="mt-1 text-sm text-slate-100">
                      {issue.message}
                    </p>
                    <p className="mt-1 text-xs text-slate-400">
                      <span className="font-medium text-slate-300">
                        Suggestion:
                      </span>{" "}
                      {issue.suggestion}
                    </p>
                  </li>
                ))}
              </ul>
            </section>
          ),
        )}

        {issues.length === 0 ? (
          <p className="text-sm text-slate-400">
            No issues reported. The full markdown report is included below for
            reference.
          </p>
        ) : null}

        {fullReport ? (
          <details className="rounded-md border border-slate-800 bg-slate-950/60 p-3">
            <summary className="cursor-pointer text-xs font-medium text-slate-300">
              Full markdown report
            </summary>
            <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap text-xs text-slate-300">
              {fullReport}
            </pre>
          </details>
        ) : null}
      </CardContent>
    </Card>
  );
}
