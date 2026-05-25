import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";

import { fetchToday } from "../api/client";
import ItemCard from "../components/ItemCard";
import WeightsPanel from "../components/WeightsPanel";
import { useHotkeys } from "../hooks/useHotkeys";

export default function Today() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["today"],
    queryFn: fetchToday,
  });
  const items = data?.items ?? [];
  const [cursor, setCursor] = useState(0);

  useEffect(() => {
    if (cursor >= items.length && items.length > 0) {
      setCursor(items.length - 1);
    }
  }, [items.length, cursor]);

  const scrollTo = useCallback((idx: number) => {
    const el = document.querySelector(`[data-item-id="${items[idx]?.id}"]`);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [items]);

  function fireAction(action: "up" | "down" | "skip") {
    const id = items[cursor]?.id;
    if (!id) return;
    const btn = document.querySelector<HTMLButtonElement>(
      `[data-item-id="${id}"] button:nth-of-type(${action === "up" ? 1 : action === "down" ? 2 : 3})`,
    );
    btn?.click();
  }

  useHotkeys({
    j: () => {
      const next = Math.min(items.length - 1, cursor + 1);
      setCursor(next);
      scrollTo(next);
    },
    k: () => {
      const prev = Math.max(0, cursor - 1);
      setCursor(prev);
      scrollTo(prev);
    },
    f: () => fireAction("up"),
    d: () => fireAction("down"),
    s: () => fireAction("skip"),
  });

  return (
    <div>
      <WeightsPanel />

      {isLoading && <p className="p-2 text-slate-500">Loading today's queue…</p>}

      {error && (
        <div className="p-2">
          <p className="mb-2 text-red-600">Failed: {String(error)}</p>
          <button
            type="button"
            className="rounded border border-slate-300 px-2 py-1"
            onClick={() => refetch()}
          >
            Retry
          </button>
        </div>
      )}

      {!isLoading && !error && items.length === 0 && (
        <div className="rounded-lg border border-dashed border-slate-300 p-6 text-slate-500 dark:border-slate-700">
          No queue for today yet. Run{" "}
          <code className="rounded bg-slate-100 px-1 py-0.5 dark:bg-slate-800">
            python -m worker.main --bootstrap
          </code>
          .
        </div>
      )}

      {items.length > 0 && (
        <p className="mb-3 text-xs text-slate-500">
          {items.length} items · cursor {cursor + 1}/{items.length} · keys: f +1 · d −1 · s skip · j/k navigate
        </p>
      )}

      <div className="space-y-3">
        {items.map((it, i) => (
          <ItemCard
            key={it.id}
            item={it}
            selected={i === cursor}
            onAction={() => setCursor(Math.min(items.length - 1, i + 1))}
          />
        ))}
      </div>
    </div>
  );
}
