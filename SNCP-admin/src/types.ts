// 后台 API 数据类型（与后端接口约定保持一致）

export type AdminSessionUser = {
  id: string;
  phone: string;
  display_name: string;
  roles: string[];
  role_labels: string[];
  avatar_url?: string | null;
};

export type AdminLoginResponse = {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AdminSessionUser;
};

export type AdminUser = {
  id: string;
  display_name: string;
  phone: string;
  roles: string[];
  role_labels?: string[];
  avatar_url?: string | null;
  created_at: string | null;
  last_login_at: string | null;
  last_active_at: string | null;
  meal_count: number;
  ai_call_count: number;
};

export type TokenStats = {
  used_total: number;
  used_today: number;
  call_total: number;
  call_today: number;
  primary_model: string;
  routing_models: AiRouteModel[];
  models: AiModelUsage[];
};

export type AiRouteModel = {
  channel_id: number;
  channel_name: string;
  provider_type: AiProviderType;
  upstream_model: string;
  display_name: string;
  priority: number;
  weight: number;
  status: 'untested' | 'healthy' | 'degraded' | 'disabled' | 'cooldown';
};

export type AiModelUsage = {
  model_key: string;
  model_name: string;
  provider: AiProviderType;
  model_kind: 'text' | 'image' | 'embedding';
  prompt_tokens: number;
  completion_tokens: number;
  token_total: number;
  call_total: number;
};

export type DailyAiModelUsage = {
  model_key: string;
  model_name: string;
  provider: AiProviderType;
  model_kind: 'text' | 'image' | 'embedding';
  call_count: number;
  token_total: number;
};

export type DailyModelUsagePoint = {
  key: string;
  label: string;
  models: DailyAiModelUsage[];
};

export type OverviewSnapshot = {
  summary: {
    total_users: number;
    active_users_30d: number;
    daily_active_users: number;
    ai_calls_total: number;
    ai_calls_today: number;
  };
  tokens: {
    text: TokenStats;
    image: TokenStats;
    embedding: TokenStats;
  };
  daily_model_usage: DailyModelUsagePoint[];
  usage_range: {
    mode: 'days' | 'all';
    days: number;
    start: string;
    end: string;
  };
  users: AdminUser[];
  users_meta: {
    limit: number;
    offset: number;
    returned: number;
    has_more: boolean;
  };
};

export type Pagination = {
  page: number;
  page_size: number;
  total: number;
  has_more: boolean;
};

export type UsersPageResponse = {
  items: AdminUser[];
  pagination: Pagination;
};

export type HealthProfile = {
  gender?: string | null;
  birth_year?: number | null;
  height_cm?: number | null;
  weight_kg?: number | null;
  chronic_conditions?: string[];
  allergies?: string[];
  taste_preferences?: string[];
};

export type UserDetailResponse = {
  user: AdminUser;
  profile: HealthProfile;
  permissions: {
    viewer_can_manage_roles: boolean;
    can_promote_to_admin: boolean;
    can_revoke_admin: boolean;
  };
};

export type RoleChangeResponse = {
  user: Pick<AdminUser, 'id' | 'roles' | 'role_labels'>;
  message: string;
};

export type HealthRule = {
  id: number;
  tag: string;
  forbidden_foods: string[];
  tips: string[];
  created_at: string | null;
  updated_at: string | null;
};

export type HealthRulesResponse = {
  rules: HealthRule[];
};

export type HealthRulePayload = {
  tag: string;
  forbidden_foods: string[];
  tips: string[];
};

export type RecipeIngredient = {
  name: string;
  amount?: string;
  role?: 'main' | 'other';
  food_id?: string | null;
  weight_g?: number | null;
};

export type RecipeFeatures = {
  summary?: string;
  aliases?: string[];
  food_category?: string;
  cooking_methods?: string[];
  flavors?: string[];
  textures?: string[];
  meal_types?: string[];
  allergens?: string[];
  allergens_verified?: boolean;
  serving_g?: number | null;
  servings?: number | null;
  nutrition_basis?: 'per_100g' | 'per_recipe' | 'per_serving' | 'unknown';
  nutrition_source?: string;
  nutrition?: Record<string, number>;
};

export type Recipe = RecipeFeatures & {
  id: number | string;
  name: string;
  cuisine?: string | null;
  cover_url?: string | null;
  source_url?: string | null;
  source_provider?: string | null;
  tags?: string[];
  ingredients?: RecipeIngredient[];
  steps?: string[];
  suitable_for?: string[];
  created_at?: string | null;
  updated_at?: string | null;
};

export type RecipesResponse = {
  recipes: Recipe[];
};

export type RecipeSource = {
  id: number;
  name: string;
  base_url: string;
  source_type: 'cook1cook' | 'themealdb_api' | 'html';
  enabled: boolean;
  description: string;
  created_at?: string | null;
  updated_at?: string | null;
};

export type RecipeReview = Omit<Recipe, 'id'> & {
  review_id: number;
  submitted_at: string;
};

export type RecipeCrawlResult = {
  goal?: number;
  collected?: number;
  failed?: number;
  instruction?: string;
  checked?: number;
  status: 'queued' | 'running' | 'paused' | 'stopped' | 'disabled' | 'clarify' | 'completed' | 'partial' | 'failed';
  job_id?: number;
  date?: string;
  message?: string;
  checked_at?: string;
  discovered?: number;
  created?: number;
  updated?: number;
  skipped?: number;
  pending?: number;
  errors?: string[];
};

export type RecipePayload = RecipeFeatures & {
  name: string;
  cuisine?: string | null;
  cover_url?: string | null;
  source_url?: string | null;
  source_provider?: string | null;
  tags?: string[];
  ingredients?: RecipeIngredient[];
  steps?: string[];
  suitable_for?: string[];
};

export type AiRecipeDraft = {
  name?: string;
  cuisine?: string | null;
  summary?: string;
  tags?: string[];
  suitable_for?: string[];
  ingredients?: RecipeIngredient[];
  steps?: string[];
  source_provider?: string | null;
};

export type AiRecipeDraftResponse = {
  recipe: AiRecipeDraft;
  provider: string;
  message?: string;
};

export type AppUpdateConfig = {
  source: 'database' | 'env';
  latest_version: string | null;
  latest_build: number;
  min_supported_build: number;
  force_update: boolean;
  published_at: string | null;
  release_notes: string[];
  android_apk_url: string | null;
  android_apk_path: string | null;
  android_release_dir: string | null;
  android_download_name: string | null;
  ios_url: string | null;
  updated_at: string | null;
};

export type AppUpdateResolved = {
  update_enabled: boolean;
  download_url: string | null;
  download_mode: string | null;
  download_name: string | null;
  message: string | null;
};

export type UpdateFile = {
  kind: 'apk' | 'hbc';
  digest: string;
  name: string;
  path: string;
  url: string;
  size: number;
  version?: string;
  build?: number;
  verified?: boolean;
  bytecode?: number;
  signing?: boolean;
};

export type AppUpdateResponse = {
  hbc: { signed: boolean; name: string; runtime: string; published_at: string; url: string; notes: string } | null;
  config: AppUpdateConfig;
  resolved: AppUpdateResolved;
  message?: string;
};

export type SaveAppUpdatePayload = {
  latest_version: string | null;
  latest_build: number;
  min_supported_build: number;
  force_update: boolean;
  release_notes: string[];
  digest?: string;
  name?: string;
};

export type AiProviderType = 'zhipu' | 'minimax' | 'deepseek' | 'qwen' | 'kimi' | 'hunyuan' | 'bytedance' | 'baidu' | 'siliconflow' | 'openai' | 'openai_compatible';
export type AiCapability = 'text' | 'vision' | 'embedding';

export type AiDeployment = {
  id?: number;
  channel_id: number;
  upstream_model: string;
  display_name: string;
  capabilities: AiCapability[];
  enabled: boolean;
  priority: number;
  weight: number;
  timeout_seconds: number;
  max_retries: number;
  cooldown_seconds: number;
  monthly_token_quota: number | null;
  cooldown_until?: string | null;
  consecutive_failures?: number;
  last_error?: string | null;
  last_success_at?: string | null;
};

export type AiChannel = {
  id: number;
  name: string;
  provider_type: AiProviderType;
  base_url: string;
  credential_masked: string | null;
  has_credential: boolean;
  enabled: boolean;
  status: 'untested' | 'healthy' | 'degraded' | 'disabled';
  last_error?: string | null;
  last_tested_at?: string | null;
  deployments: AiDeployment[];
};

export type AiPoolOverview = {
  router_mode: 'legacy' | 'pool';
  master_key_configured: boolean;
  provider_presets: Record<AiProviderType, { label: string; base_url: string }>;
  channels: AiChannel[];
};

export type AiDiscoveredModel = {
  id: string;
  owned_by: string;
  capabilities?: AiCapability[];
  source?: 'upstream' | 'catalog' | 'upstream+catalog';
};

export type AiModelDiscoveryResponse = {
  channel_id: number;
  channel_name: string;
  count: number;
  models: AiDiscoveredModel[];
  warning?: string | null;
};

export type AiBatchTestResponse = {
  ok: boolean;
  summary: {
    channels: number;
    deployments: number;
    passed: number;
    failed: number;
  };
  results: Array<{
    channel_id: number;
    channel_name: string;
    ok: boolean;
    error?: string | null;
    deployments: Array<{
      deployment_id: number;
      model: string;
      capabilities?: AiCapability[];
      ok: boolean;
      latency_ms?: number;
      error?: string;
    }>;
  }>;
};

export type AiUsageModel = {
  model_name: string;
  capabilities: AiCapability[];
  calls: number;
  total_tokens: number;
  average_latency_ms: number;
};

export type AiUsageResponse = {
  days: number;
  attempts: number;
  success_rate: number;
  channels: Array<{
    channel_id: number;
    channel_name: string;
    provider_type: AiProviderType;
    calls: number;
    total_tokens: number;
    prompt_tokens: number;
    completion_tokens: number;
    average_latency_ms: number;
    models?: AiUsageModel[];
  }>;
};
