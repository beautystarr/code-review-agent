import { Button, Card, CardContent, CardHeader, CardTitle, Textarea } from "./ui";

interface CodeInputProps {
  diff: string;
  onDiffChange: (next: string) => void;
  onSubmit: () => void;
  busy: boolean;
  error?: string | null;
}

export function CodeInput({
  diff,
  onDiffChange,
  onSubmit,
  busy,
  error,
}: CodeInputProps) {
  const canSubmit = diff.trim().length > 0 && !busy;

  return (
    <Card className="flex h-full flex-col">
      <CardHeader>
        <CardTitle>Diff Input</CardTitle>
        <p className="text-xs text-slate-400">
          Paste a unified diff. The backend parses it, fans out to 5 agents in
          parallel, and streams progress back over SSE.
        </p>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-3">
        <Textarea
          value={diff}
          onChange={(e) => onDiffChange(e.target.value)}
          placeholder={"diff --git a/foo.py b/foo.py\n@@ ... @@\n-old\n+new"}
          className="min-h-[300px] flex-1 resize-none"
          disabled={busy}
        />
        <div className="flex items-center justify-between gap-3">
          <span className="text-xs text-slate-500">
            {diff.length.toLocaleString()} chars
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
