import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { fetchActionsFor, postAction } from "../api/client";
import type { ItemCard as ItemCardData } from "../api/types";
import { discussLinks } from "../lib/discuss";

interface Props {
  item: ItemCardData;
  selected?: boolean;
  onAction?: (a: "up" | "down" | "skip") => void;
  sessionId?: string | null;
}

const ACTION_LABEL: Record<string, string> = { up: "+1", down: "−1", skip: "skip" };

export default function ItemCard({ item, selected, onAction, sessionId }: Props) {
  const qc = useQueryClient();

  const { data: actions } = useQuery({
    queryKey: ["actions", item.id],
    queryFn: () => fetchActionsFor(item.id),
    staleTime: 60_000,
  });

  const lastAction = actions?.[0]?.action;

  const mutate = useMutation({
    mutationFn: (action: "up" | "down" | "skip") =>
      postAction({ item_id: item.id, action, session_id: sessionId ?? undefined }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["actions", item.id] });
    },
  });

  const handle = (action: "up" | "down" | "skip") => {
    mutate.mutate(action);
    onAction?.(action);
  };

  const links = discussLinks(item.url, item.title);
  const ring = selected ? "ring-2 ring-violet-400" : "ring-1 ring-slate-200 dark:ring-slate-700";

  return (
    <article
      data-item-id={item.id}
      className={`rounded-lg bg-white p-4 shadow-sm dark:bg-slate-800 ${ring}`}
    >
      <header className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-medium leading-snug">
          <Link to={`/reader/${item.id}`} className="hover:underline">
            {item.title || "(untitled)"}
          </Link>
        </h2>
        <div className="text-xs text-slate-500">
          <span>{item.feed_name}</span>
          {item.features?.reading_minutes != null && (
            <span> · {item.features.reading_minutes} min</span>
          )}
        </div>
      </header>

      {item.features?.summary && (
        <p className="mb-3 text-sm text-slate-700 dark:text-slate-300">{item.features.summary}</p>
      )}

      <div className="mb-3 flex flex-wrap gap-1.5 text-xs">
        {item.features?.topics.map((t) => (
          <span
            key={t}
            className="rounded bg-slate-100 px-2 py-0.5 text-slate-700 dark:bg-slate-700 dark:text-slate-200"
          >
            #{t}
          </span>
        ))}
        {item.features?.dominant_tone && (
          <span className="rounded bg-violet-100 px-2 py-0.5 text-violet-800 dark:bg-violet-900/40 dark:text-violet-200">
            {item.features.dominant_tone}
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 text-sm">
        {(["up", "down", "skip"] as const).map((a) => (
          <button
            key={a}
            type="button"
            onClick={() => handle(a)}
            disabled={mutate.isPending}
            className={`rounded border px-2 py-1 transition ${
              lastAction === a
                ? "border-violet-500 bg-violet-100 text-violet-900 dark:bg-violet-900/40 dark:text-violet-200"
                : "border-slate-300 hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-700"
            }`}
          >
            {ACTION_LABEL[a]}
          </button>
        ))}

        <Link
          to={`/reader/${item.id}`}
          className="ml-auto rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-700"
        >
          Reader
        </Link>
        <a
          href={item.url}
          target="_blank"
          rel="noreferrer"
          className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-700"
        >
          Original
        </a>

        <details className="relative">
          <summary className="cursor-pointer list-none rounded border border-slate-300 px-2 py-1 hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-700">
            Discuss ▾
          </summary>
          <ul className="absolute right-0 z-10 mt-1 w-40 rounded border border-slate-200 bg-white p-1 text-sm shadow-lg dark:border-slate-700 dark:bg-slate-800">
            {(["hn", "reddit", "x", "lobsters"] as const).map((k) => (
              <li key={k}>
                <a
                  href={links[k]}
                  target="_blank"
                  rel="noreferrer"
                  className="block rounded px-2 py-1 hover:bg-slate-100 dark:hover:bg-slate-700"
                >
                  {k === "hn" ? "Hacker News" : k === "x" ? "X" : k[0].toUpperCase() + k.slice(1)}
                </a>
              </li>
            ))}
          </ul>
        </details>
      </div>
    </article>
  );
}
