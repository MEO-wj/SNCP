import type { NutritionValues } from '@/types/nutrition';
import type { Recipe } from '@/types/recipe';

export type AiRecognizedItem = {
  name: string;
  food_name: string;
  canonical_name?: string;
  display_name?: string;
  category?: string;
  food_category?: string | null;
  confidence?: number | null;
  weight_g?: number | null;
  source?: string | null;
  nutrition?: Partial<NutritionValues>;
  matched?: boolean;
  notes?: string | null;
  bbox?: [number, number, number, number] | null;
};

export type AiRecognitionResult = {
  items: AiRecognizedItem[];
  provider: string;
  message?: string;
  scene_summary?: string;
  image_width?: number | null;
  image_height?: number | null;
  recognition_path?: 'yolo' | 'vision' | 'review_failed' | 'text' | 'catalog';
};

export type AiNutritionInsight = {
  summary: string;
  strengths: string[];
  risks: string[];
  next_actions: string[];
};

export type AiNutritionResult = {
  totals: Record<string, number>;
  macro_ratio: Record<string, number>;
  goal_checks: Record<string, unknown>[];
  warnings: string[];
  suggestions: string[];
  ai: {
    analysis: AiNutritionInsight;
    provider: string;
    message?: string;
  };
};

export type AiRecommendationResult = {
  version: string;
  total: number;
  offset: number;
  has_more: boolean;
  // 直接回传给下一次换批，跨轮时可大于等于 total。
  next_offset?: number;
  matching?: {
    cold_start: boolean;
    library_total: number;
    eligible_total: number;
    exclusions: Record<string, number>;
    vector_mode: 'none' | 'embedding' | 'local' | 'failed';
    vector_total: number;
  };
  reused_order?: boolean;
  refill?: { job_id?: number; status: string } | null;
  items: (Recipe & { recipe_id: number; reason: string })[];
  provider: string;
  message?: string;
};

export type AiRecipeDraft = {
  name?: string;
  cuisine?: string | null;
  summary?: string;
  tags?: string[];
  suitable_for?: string[];
  ingredients?: { name: string; amount?: string }[];
  steps?: string[];
  source_provider?: string | null;
};

export type AiRecipeDraftResult = {
  recipe: AiRecipeDraft;
  provider: string;
  message?: string;
};
