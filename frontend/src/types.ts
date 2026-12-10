export type Candidate = {
  name: string;
  chinese_name?: string;
  description?: string;
  source: string;
  post_count?: number;
  category?: number | string | null;
  /** Tag 分類（由伺服器依規則判斷），例如 hair、clothing、character。 */
  group?: string;
  /** 本機「相似 Tag」的依據，例如「Danbooru Tag 群組「hair styles › Tied hair」」。 */
  similarity_reason?: string;
  localization_source?: "cache" | "ai_inference" | "catalog";
};

export type TagGroup = {
  key: string;
  label: string;
  /** 有內建常用 Tag，可在「分類瀏覽」中選擇。 */
  browsable: boolean;
};

export type Provider = "strata" | "gemini" | "openrouter";

export const PROVIDER_NAMES: Record<Provider, string> = {
  strata: "本機 Strata",
  gemini: "Gemini",
  openrouter: "OpenRouter",
};

export type Settings = {
  inference_provider: Provider;
  strata_model: string;
  strata_endpoint: string;
  gemini_model: string;
  openrouter_model: string;
  danbooru_credentials_configured: boolean;
  gemini_credentials_configured: boolean;
  openrouter_credentials_configured: boolean;
};

export type Attempt = (action: () => Promise<void>) => Promise<void>;

export type TagDatabaseStatus = {
  available: boolean;
  ready: boolean;
  /** 本機資料庫含有找相似 Tag 用的資料（群組頁、上下層關係）。 */
  similar_ready?: boolean;
  last_synced_at?: string | null;
  counts?: { tags: number; aliases: number; other_names: number; [key: string]: number };
  sync?: { state: "idle" | "running" | "failed"; stage: string | null; saved: number; error: string | null };
  translation?: {
    state: "idle" | "running" | "paused" | "failed";
    error: string | null;
    done: number;
    total: number;
    failed: number;
  };
};
