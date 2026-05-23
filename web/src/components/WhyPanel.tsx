import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { createSession } from "../api/client";
import type { SessionResponse } from "../api/types";

interface Props {
  session: SessionResponse;
  onSession: (s: SessionResponse) => void;
}

export default function WhyPanel({ session, onSession }: Props) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editor, setEditor] = useState(() => JSON.stringify(session.weights, null, 2));
  const [parseError, setParseError] = useState<string | null>(null);

  useEffect(() => {
    setEditor(JSON.stringify(session.weights, null, 2));
  }, [session.weights]);

  const apply = useMutation({
    mutationFn: async () => {
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(editor);
      } catch (e) {
        throw new Error(`Invalid JSON: ${String(e)}`);
      }
      return createSession({
        weights: parsed,
        randomness: session.randomness,
      });
    },
    onSuccess: (s) => {
      onSession(s);
      setParseError(null);
      qc.invalidateQueries({ queryKey: ["today"] });
    },
    onError: (e) => setParseError(String(e)),
  });

  return (
    <details
      open={open}
      onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}
      className="mb-4 rounded-lg border border-slate-200 bg-white p-3 text-sm dark:border-slate-700 dark:bg-slate-800"
    >
      <summary className="cursor-pointer select-none text-slate-700 dark:text-slate-300">
        {session.degraded ? "⚠ Why these results? (LLM degraded)" : "Why these results?"}
      </summary>
      <div className="mt-3 space-y-3">
        <p className="text-slate-600 dark:text-slate-300">
          {session.reasoning || <em className="text-slate-400">(no reasoning)</em>}
        </p>
        <label className="block text-xs uppercase tracking-wide text-slate-500">
          Weights JSON (edit + apply to override the LLM)
        </label>
        <textarea
          value={editor}
          onChange={(e) => setEditor(e.target.value)}
          spellCheck={false}
          rows={Math.min(20, editor.split("\n").length + 1)}
          className="w-full rounded border border-slate-300 bg-slate-50 p-2 font-mono text-xs dark:border-slate-600 dark:bg-slate-900"
        />
        {parseError && <p className="text-xs text-red-600">{parseError}</p>}
        <button
          type="button"
          onClick={() => apply.mutate()}
          disabled={apply.isPending}
          className="rounded bg-slate-900 px-3 py-1.5 text-xs text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-slate-100 dark:text-slate-900"
        >
          {apply.isPending ? "…" : "Apply weights"}
        </button>
      </div>
    </details>
  );
}
