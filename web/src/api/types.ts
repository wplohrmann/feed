export interface Features {
  summary: string;
  summary_source: "rss" | "llm";
  topics: string[];
  content_type: string;
  reading_minutes: number;
  depth: number;
  novelty: number;
  quality: number;
  tone_scores: Record<string, number>;
  dominant_tone: string;
}

export interface ItemCard {
  id: string;
  url: string;
  feed_id: string;
  feed_name: string;
  title: string;
  published_at: string | null;
  word_count: number;
  features: Features | null;
}

export interface ItemDetail extends ItemCard {
  content_html: string | null;
  content_text: string | null;
  rss_summary: string | null;
}

export interface TodayResponse {
  date: string;
  session_id: string | null;
  items: ItemCard[];
}

export interface ActionRecord {
  id: string;
  item_id: string;
  action: "up" | "down" | "skip";
  prose: string | null;
  session_id: string | null;
  acted_at: string;
}

export interface SessionResponse {
  id: string;
  query: string | null;
  weights: Record<string, unknown>;
  randomness: number;
  profile_id: string | null;
  started_at: string;
  reasoning?: string | null;
  degraded?: boolean;
  item_ids?: string[];
}
