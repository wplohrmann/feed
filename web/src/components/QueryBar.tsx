import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { createSession } from "../api/client";
import type { SessionResponse } from "../api/types";

interface Props {
  onSession: (s: SessionResponse) => void;
}

export default function QueryBar({ onSession }: Props) {
  const qc = useQueryClient();
  const [query, setQuery] = useState("");
  const [randomness, setRandomness] = useState(0);

  const mutate = useMutation({
    mutationFn: () => createSession({ query: query || undefined, randomness }),
    onSuccess: (s) => {
      onSession(s);
      qc.invalidateQueries({ queryKey: ["today"] });
    },
  });

  return (
    <form
      className="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-700 dark:bg-slate-800"
      onSubmit={(e) => {
        e.preventDefault();
        mutate.mutate();
      }}
    >
      <input
        type="text"
        placeholder='Show me …  e.g. "long-form philosophical essays"'
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        className="min-w-0 flex-1 rounded border border-slate-300 bg-white px-2 py-1.5 text-sm dark:border-slate-600 dark:bg-slate-900"
      />
      <label className="flex items-center gap-1 text-xs text-slate-500">
        <span>random</span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.05}
          value={randomness}
          onChange={(e) => setRandomness(Number(e.target.value))}
          className="w-24"
        />
        <span className="tabular-nums">{randomness.toFixed(2)}</span>
      </label>
      <button
        type="submit"
        disabled={mutate.isPending}
        className="rounded bg-slate-900 px-3 py-1.5 text-sm text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-slate-100 dark:text-slate-900"
      >
        {mutate.isPending ? "…" : "Generate"}
      </button>
      {mutate.isError && (
        <span className="w-full text-xs text-red-600">
          Failed: {String(mutate.error)}
        </span>
      )}
    </form>
  );
}
