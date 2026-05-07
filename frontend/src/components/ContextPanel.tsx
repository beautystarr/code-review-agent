import { useCallback, useEffect, useState } from "react";
import { type CollectionInfo, getCollections } from "@/lib/api";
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
  const [collections, setCollections] = useState<CollectionInfo[]>([]);
  const [loadingCols, setLoadingCols] = useState(false);
  const [colsError, setColsError] = useState<string | null>(null);

  const fetchCollections = useCallback(async () => {
    setLoadingCols(true);
    setColsError(null);
    try {
      const data = await getCollections();
      setCollections(data.collections);
      // Auto-select first if nothing selected yet
      if (!repoIndexId && data.collections.length > 0) {
        onRepoIndexIdChange(data.collections[0].collection_name);
      }
    } catch (e) {
      setColsError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoadingCols(false);
    }
  }, [repoIndexId, onRepoIndexIdChange]);

  // Load whenever RAG is toggled on
  useEffect(() => {
    if (useRag) fetchCollections();
  }, [useRag]); // eslint-disable-line react-hooks/exhaustive-deps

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
        {/* Commit message */}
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

        {/* RAG toggle + collection picker */}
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

          {useRag && (
            <div className="flex flex-col gap-1.5">
              <div className="flex items-center gap-2">
                <select
                  value={repoIndexId}
                  onChange={(e) => onRepoIndexIdChange(e.target.value)}
                  disabled={busy || loadingCols}
                  className={cn(
                    "flex-1 rounded-md border border-slate-800 bg-slate-950/80 px-2 py-1.5",
                    "text-xs text-slate-200",
                    "focus:outline-none focus:ring-2 focus:ring-blue-400",
                    "disabled:cursor-not-allowed disabled:opacity-50",
                  )}
                >
                  {collections.length === 0 && !loadingCols && (
                    <option value="">— 无可用知识库 —</option>
                  )}
                  {loadingCols && <option value="">加载中…</option>}
                  {collections.map((c) => (
                    <option key={c.collection_name} value={c.collection_name}>
                      {c.collection_name} ({c.chunk_count.toLocaleString()} chunks)
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={fetchCollections}
                  disabled={busy || loadingCols}
                  title="刷新知识库列表"
                  className={cn(
                    "rounded-md border border-slate-700 bg-slate-800 px-2 py-1.5",
                    "text-xs text-slate-300 hover:bg-slate-700",
                    "disabled:cursor-not-allowed disabled:opacity-50",
                  )}
                >
                  ↻
                </button>
              </div>
              {colsError && (
                <p className="text-xs text-rose-400">{colsError}</p>
              )}
              <p className="text-xs text-slate-500">
                知识库来自 POST /index。检索失败时自动降级，不阻塞 Review。
              </p>
            </div>
          )}

          {!useRag && (
            <p className="text-xs text-slate-500">
              Off — behaviour matches v0.2.
            </p>
          )}

          {ragActive !== null && (
            <div className="flex justify-end">
              <Badge tone={ragActive ? "success" : "neutral"}>
                {ragActive ? "RAG active" : "RAG inactive"}
              </Badge>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
