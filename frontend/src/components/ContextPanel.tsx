import { Badge, Card, CardContent, CardHeader, CardTitle, Textarea } from "./ui";
import { cn } from "@/lib/cn";

interface ContextPanelProps {
  commitMessage: string;
  onCommitMessageChange: (next: string) => void;
  useRag: boolean;
  onUseRagChange: (next: boolean) => void;
  repoIndexId: string;
  onRepoIndexIdChange: (next: string) => void;
  ragActive: boolean | null;
  busy: boolean;
}

export function ContextPanel({
  commitMessage,
  onCommitMessageChange,
  useRag,
  onUseRagChange,
  repoIndexId,
  onRepoIndexIdChange,
  ragActive,
  busy,
}: ContextPanelProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Context (v0.4)</CardTitle>
        <p className="text-xs text-slate-400">
          Optional commit message + RAG retrieval. Both feed every agent's
          prompt; turning them off matches v0.2 exactly.
        </p>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-col gap-1">
          <label
            htmlFor="commit-message"
            className="text-xs font-medium text-slate-300"
          >
            Commit message
          </label>
          <Textarea
            id="commit-message"
            value={commitMessage}
            onChange={(e) => onCommitMessageChange(e.target.value)}
            placeholder="fix(auth): drop legacy session token storage"
            className="min-h-[64px] resize-none"
            disabled={busy}
          />
        </div>

        <div className="flex flex-col gap-2 rounded-md border border-slate-800 bg-slate-950/60 px-3 py-2">
          <label className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-slate-300">
              Use RAG context
            </span>
            <input
              type="checkbox"
              checked={useRag}
              disabled={busy}
              onChange={(e) => onUseRagChange(e.target.checked)}
              className="h-4 w-4 cursor-pointer accent-blue-500 disabled:cursor-not-allowed"
            />
          </label>
          <input
            type="text"
            value={repoIndexId}
            onChange={(e) => onRepoIndexIdChange(e.target.value)}
            placeholder="repo_index_id (Milvus collection)"
            disabled={busy || !useRag}
            spellCheck={false}
            className={cn(
              "w-full rounded-md border border-slate-800 bg-slate-950/80 px-2 py-1.5",
              "font-mono text-xs text-slate-200 placeholder:text-slate-500",
              "focus:outline-none focus:ring-2 focus:ring-blue-400",
              "disabled:cursor-not-allowed disabled:opacity-50",
            )}
          />
          <div className="flex items-center justify-between">
            <span className="text-xs text-slate-500">
              {useRag
                ? "Retrieval is on; failures degrade silently."
                : "Off — behaviour matches v0.2."}
            </span>
            {ragActive !== null ? (
              <Badge tone={ragActive ? "success" : "neutral"}>
                {ragActive ? "RAG active" : "RAG inactive"}
              </Badge>
            ) : null}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
