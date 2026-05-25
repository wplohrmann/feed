import { authedFetch } from "../lib/auth";
import type {
  ActionRecord,
  ItemDetail,
  TodayResponse,
  Weights,
  WeightsResponse,
} from "./types";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`HTTP ${res.status}: ${body || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export async function fetchToday(): Promise<TodayResponse> {
  return json<TodayResponse>(await authedFetch("/api/items/today"));
}

export async function fetchItem(id: string): Promise<ItemDetail> {
  return json<ItemDetail>(await authedFetch(`/api/items/${id}`));
}

export async function fetchActionsFor(itemId: string): Promise<ActionRecord[]> {
  return json<ActionRecord[]>(
    await authedFetch(`/api/actions?item_id=${encodeURIComponent(itemId)}`),
  );
}

export async function postAction(input: {
  item_id: string;
  action: "up" | "down" | "skip";
  prose?: string;
}): Promise<ActionRecord> {
  return json<ActionRecord>(
    await authedFetch("/api/actions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }),
  );
}

export async function fetchWeights(): Promise<WeightsResponse> {
  return json<WeightsResponse>(await authedFetch("/api/weights"));
}

export async function saveWeights(weights: Weights): Promise<WeightsResponse> {
  return json<WeightsResponse>(
    await authedFetch("/api/weights", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ weights }),
    }),
  );
}
