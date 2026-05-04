import { Button, Card, CardContent, CardHeader, CardTitle, Textarea } from "./ui";
import { cn } from "@/lib/cn";

export type InputMode = "diff" | "url";

interface CodeInputProps {
  inputMode: InputMode;
  onInputModeChange: (mode: InputMode) => void;
  diff: string;
  onDiffChange: (next: string) => void;
  prUrl: string;
  onPrUrlChange: (next: string) => void;
  onSubmit: () => void;
  busy: boolean;
  error?: string | null;
}

const MODE_TABS: { value: InputMode; label: string }[] = [
  { value: "diff", label: "Diff Text" },
  { value: "url", label: "Use PR URL" },
];

export function CodeInput({
  inputMode,
  onInputModeChange,
  diff,
  onDiffChange,
  prUrl,
  onPrUrlChange,
  onSubmit,
  busy,
  error,
}: CodeInputProps) {
  const filled =
    inputMode === "diff" ? diff.trim().length > 0 : prUrl.trim().length > 0;
  const canSubmit = filled && !busy;

  return (
    <Card className="flex h-full flex-col">
      <CardHeader>
        <CardTitle>Diff Input</CardTitle>
        <p className="text-xs text-slate-400">
          Paste a unified diff or a public GitHub PR URL. The backend parses it,
          fans out to 5 agents in parallel, and streams progress back over SSE.
        </p>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-3">
        <div
          role="tablist"
          aria-label="Input mode"
          className="inline-flex w-fit rounded-md border border-slate-800 bg-slate-950/60 p-0.5 text-xs"
        >
          {MODE_TABS.map((tab) => {
            const active = tab.value === inputMode;
            return (
              <button
                key={tab.value}
                type="button"
                role="tab"
                aria-selected={active}
                disabled={busy}
                onClick={() => onInputModeChange(tab.value)}
                className={cn(
                  "rounded px-3 py-1 transition",
                  active
                    ? "bg-blue-600 text-white"
                    : "text-slate-400 hover:text-slate-200",
                  "disabled:cursor-not-allowed disabled:opacity-50",
                )}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {inputMode === "diff" ? (
          <Textarea
            value={diff}
            onChange={(e) => onDiffChange(e.target.value)}
            placeholder={"diff --git a/foo.py b/foo.py\n@@ ... @@\n-old\n+new"}
            className="min-h-[300px] flex-1 resize-none"
            disabled={busy}
          />
        ) : (
          <div className="flex flex-1 flex-col gap-2">
            <input
              type="url"
              value={prUrl}
              onChange={(e) => onPrUrlChange(e.target.value)}
              placeholder="https://github.com/owner/repo/pull/123"
              disabled={busy}
              spellCheck={false}
              className={cn(
                "w-full rounded-md border border-slate-800 bg-slate-950/80 p-3",
                "font-mono text-xs text-slate-200 placeholder:text-slate-500",
                "focus:outline-none focus:ring-2 focus:ring-blue-400",
                "disabled:cursor-not-allowed disabled:opacity-50",
              )}
            />
            <p className="text-xs text-slate-500">
              Public PRs only. The backend fetches the unified diff via
              GitHub's <code className="text-slate-400">.diff</code> endpoint —
              no OAuth.
            </p>
          </div>
        )}

        <div className="flex items-center justify-between gap-3">
          <span className="text-xs text-slate-500">
            {inputMode === "diff"
              ? `${diff.length.toLocaleString()} chars`
              : prUrl.trim().length > 0
                ? "URL ready"
                : "URL required"}
          </span>
          <Button onClick={onSubmit} disabled={!canSubmit}>
            {busy ? "Running…" : "Run Review"}
          </Button>
        </div>
        {error ? (
          <p className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            {error}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
