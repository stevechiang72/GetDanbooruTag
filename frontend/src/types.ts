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

/** 作用中清單：正向、負面兩區（各自依順序）與權重。 */
/**
 * 作用中清單的全部內容。trigger 是 LoRA 觸發詞（ADR 0018），原樣放在 Prompt 最前面；
 * trigger_links 是觸發詞連動的 Tag，值為 true 表示是觸發詞幫忙選起來的（刪掉那個詞時會一起取消）。
 */
export type ActiveList = {
  tags: string[];
  negative_tags: string[];
  weights: Record<string, number>;
  trigger: string;
  trigger_links: Record<string, boolean>;
};

/** PUT /api/tag-list/trigger 的回應：unmatched 是沒對到 Tag 的詞；linking_failed 是查不到資料庫、只存了文字。 */
export type TriggerResult = ActiveList & { unmatched: string[]; linking_failed: boolean };

/** 最近用過與收藏（ADR 0016）：Tag 名稱，新的在前；最近用過只保留 recent_limit 個。 */
export type MyTags = { recent: string[]; favorites: string[]; recent_limit: number };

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
  /** 離線版：資料庫固定不更新，沒有 AI 與 API Key 設定。 */
  standalone?: boolean;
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

export type Section = "positive" | "negative";

/** Danbooru 的一個 Tag 群組頁（tag_group:），放在某個書架上。 */
export type BrowsePage = { id: string; label: string; count: number };

/** 左側的一個分類書架：內建「常用」Tag，加上本機 Tag 資料庫裡的 Danbooru Tag 群組頁。 */
export type Shelf = { key: string; label: string; group: string; curated: string[]; pages: BrowsePage[] };

/** 中間區域顯示的一段 Tag（Tag 群組頁的一節、某分類的常用 Tag，或搜尋結果）。 */
export type ChipSection = { title: string; candidates: Candidate[] };
