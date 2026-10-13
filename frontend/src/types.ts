export type Candidate = {
  name: string;
  chinese_name?: string;
  description?: string;
  source: string;
  post_count?: number;
  localization_source?: "cache" | "ai_inference";
};

export type Settings = {
  inference_provider: "strata" | "gemini";
  strata_model: string;
  strata_endpoint: string;
  gemini_model: string;
  danbooru_credentials_configured: boolean;
  gemini_credentials_configured: boolean;
};

export type Attempt = (action: () => Promise<void>) => Promise<void>;
