import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { fetchWeights, saveWeights } from "../api/client";
import type { Weights } from "../api/types";

const TONES = [
  "technical",
  "philosophical",
  "journalistic",
  "casual",
  "sensational",
] as const;

const TARGET_LENGTHS = ["short", "medium", "long", "any"] as const;

interface ScalarRowProps {
  label: string;
  value: number;
  onChange: (n: number) => void;
  min: number;
  max: number;
  step?: number;
  hint?: string;
}

function ScalarRow({ label, value, onChange, min, max, step = 0.05, hint }: ScalarRowProps) {
  return (
    <div className="grid grid-cols-[8rem_1fr_5rem] items-center gap-2 text-sm">
      <label className="text-slate-700 dark:text-slate-300">
        {label}
        {hint && <span className="ml-1 text-xs text-slate-400">{hint}</span>}
      </label>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
      <input
        type="number"
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="rounded border border-slate-300 bg-white px-2 py-1 text-right tabular-nums dark:border-slate-600 dark:bg-slate-900"
      />
    </div>
  );
}

function unionTopicKeys(weights: Weights, availableTopics: string[]): string[] {
  const set = new Set<string>(availableTopics);
  for (const k of Object.keys(weights.topic_boost ?? {})) set.add(k);
  return Array.from(set).sort();
}

export default function WeightsPanel() {
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({
    queryKey: ["weights"],
    queryFn: fetchWeights,
  });

  const [draft, setDraft] = useState<Weights | null>(null);

  useEffect(() => {
    if (data?.weights) setDraft(structuredClone(data.weights));
  }, [data?.weights]);

  const topicKeys = useMemo(() => {
    if (!data || !draft) return [];
    return unionTopicKeys(draft, data.available_topics);
  }, [data, draft]);

  const mutate = useMutation({
    mutationFn: (w: Weights) => saveWeights(w),
    onSuccess: (resp) => {
      qc.setQueryData(["weights"], resp);
    },
  });

  const dirty =
    !!data && !!draft && JSON.stringify(data.weights) !== JSON.stringify(draft);

  if (isLoading) {
    return (
      <details className="mb-4 rounded-lg border border-slate-200 bg-white p-3 text-sm dark:border-slate-700 dark:bg-slate-800">
        <summary className="cursor-pointer text-slate-700 dark:text-slate-300">Weights</summary>
        <p className="mt-2 text-slate-500">Loading…</p>
      </details>
    );
  }

  if (error || !data || !draft) {
    return (
      <details className="mb-4 rounded-lg border border-red-300 bg-white p-3 text-sm dark:border-red-700 dark:bg-slate-800">
        <summary className="cursor-pointer text-red-600">Weights — failed to load</summary>
        <p className="mt-2 text-xs">{String(error ?? "no weights")}</p>
      </details>
    );
  }

  const setScalar = <K extends keyof Weights>(k: K) => (v: Weights[K]) =>
    setDraft((d) => (d ? { ...d, [k]: v } : d));

  const setTone = (tone: string) => (v: number) =>
    setDraft((d) => (d ? { ...d, tone: { ...d.tone, [tone]: v } } : d));

  const setTopic = (topic: string) => (v: number) =>
    setDraft((d) => (d ? { ...d, topic_boost: { ...d.topic_boost, [topic]: v } } : d));

  return (
    <details className="mb-4 rounded-lg border border-slate-200 bg-white p-3 text-sm dark:border-slate-700 dark:bg-slate-800">
      <summary className="cursor-pointer select-none text-slate-700 dark:text-slate-300">
        Weights{dirty && " · unsaved"}
      </summary>

      <div className="mt-3 space-y-1.5">
        <ScalarRow label="feed_trust" value={draft.feed_trust} onChange={setScalar("feed_trust")} min={0} max={2} />
        <ScalarRow label="depth" value={draft.depth} onChange={setScalar("depth")} min={-1} max={2} />
        <ScalarRow label="novelty" value={draft.novelty} onChange={setScalar("novelty")} min={-1} max={2} />
        <ScalarRow label="quality" value={draft.quality} onChange={setScalar("quality")} min={-1} max={2} />
        <ScalarRow label="recency" value={draft.recency} onChange={setScalar("recency")} min={-1} max={2} />
        <ScalarRow label="half_life" value={draft.half_life} onChange={setScalar("half_life")} min={1} max={336} step={1} hint="hours" />
        <ScalarRow label="p_up" value={draft.p_up} onChange={setScalar("p_up")} min={-1} max={3} hint="learned prior" />
        <ScalarRow label="length_pref" value={draft.length_pref} onChange={setScalar("length_pref")} min={0} max={1} />

        <div className="grid grid-cols-[8rem_1fr] items-center gap-2">
          <label className="text-slate-700 dark:text-slate-300">target_length</label>
          <select
            value={draft.target_length}
            onChange={(e) => setScalar("target_length")(e.target.value as Weights["target_length"])}
            className="rounded border border-slate-300 bg-white px-2 py-1 dark:border-slate-600 dark:bg-slate-900"
          >
            {TARGET_LENGTHS.map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </select>
        </div>
      </div>

      <h3 className="mt-4 mb-1 text-xs uppercase tracking-wide text-slate-500">Tone</h3>
      <div className="space-y-1.5">
        {TONES.map((t) => (
          <ScalarRow
            key={t}
            label={t}
            value={draft.tone[t] ?? 0}
            onChange={setTone(t)}
            min={-1}
            max={1}
          />
        ))}
      </div>

      <h3 className="mt-4 mb-1 text-xs uppercase tracking-wide text-slate-500">
        Topics{topicKeys.length === 0 && " — (none yet)"}
      </h3>
      <div className="space-y-1.5">
        {topicKeys.map((t) => (
          <ScalarRow
            key={t}
            label={t}
            value={draft.topic_boost[t] ?? 0}
            onChange={setTopic(t)}
            min={-1}
            max={1}
          />
        ))}
      </div>

      <div className="mt-4 flex items-center gap-2">
        <button
          type="button"
          onClick={() => mutate.mutate(draft)}
          disabled={!dirty || mutate.isPending}
          className="rounded bg-slate-900 px-3 py-1.5 text-xs text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-slate-100 dark:text-slate-900"
        >
          {mutate.isPending ? "Saving…" : "Submit"}
        </button>
        <button
          type="button"
          onClick={() => setDraft(structuredClone(data.weights))}
          disabled={!dirty || mutate.isPending}
          className="rounded border border-slate-300 px-3 py-1.5 text-xs hover:bg-slate-100 disabled:opacity-50 dark:border-slate-600 dark:hover:bg-slate-700"
        >
          Reset
        </button>
        <span className="text-xs text-slate-500">
          Applied at the next 3am refresh.
        </span>
        {mutate.isError && (
          <span className="text-xs text-red-600">
            {String(mutate.error)}
          </span>
        )}
      </div>
    </details>
  );
}
