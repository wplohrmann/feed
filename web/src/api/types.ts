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
  p_up: number | null;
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
  items: ItemCard[];
}

export interface ActionRecord {
  id: string;
  item_id: string;
  action: "up" | "down" | "skip";
  prose: string | null;
  acted_at: string;
}

export interface Weights {
  feed_trust: number;
  depth: number;
  novelty: number;
  quality: number;
  recency: number;
  half_life: number;
  p_up: number;
  tone: Record<string, number>;
  topic_boost: Record<string, number>;
  target_length: "short" | "medium" | "long" | "any";
  length_pref: number;
}

export interface WeightsResponse {
  weights: Weights;
  available_topics: string[];
  updated_at: string | null;
}
