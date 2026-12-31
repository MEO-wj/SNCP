// 后台业务接口：总览、用户、健康规则、公共食谱、应用更新

import { apiRequest } from './client';
import type {
  AiRecipeDraftResponse,
  AppUpdateResponse,
  HealthRule,
  HealthRulePayload,
  HealthRulesResponse,
  OverviewSnapshot,
  Recipe,
  RecipePayload,
  RecipesResponse,
  RecipeSource,
  RecipeCrawlResult,
  RecipeReview,
  RoleChangeResponse,
  SaveAppUpdatePayload,
  UserDetailResponse,
  UsersPageResponse,
  AiChannel,
  AiBatchTestResponse,
  AiCapability,
  AiDeployment,
  AiModelDiscoveryResponse,
  AiPoolOverview,
  AiProviderType,
  AiUsageResponse,
} from '../types';

// ---------- 总览 ----------

export async function fetchOverview(days = 7, usersLimit = 10): Promise<OverviewSnapshot> {
  return apiRequest<OverviewSnapshot>(`/api/admin/overview?days=${days}&users_limit=${usersLimit}`);
}

// ---------- 用户 ----------

export type UsersQuery = {
  q?: string;
  role?: string;
  page?: number;
  pageSize?: number;
};

export async function fetchUsers(query: UsersQuery): Promise<UsersPageResponse> {
  const params = new URLSearchParams();
  if (query.q) params.set('q', query.q);
  if (query.role) params.set('role', query.role);
  params.set('page', String(query.page || 1));
  params.set('page_size', String(query.pageSize || 20));
  return apiRequest<UsersPageResponse>(`/api/admin/users?${params.toString()}`);
}

export async function fetchUserDetail(userId: string): Promise<UserDetailResponse> {
  return apiRequest<UserDetailResponse>(`/api/admin/users/${encodeURIComponent(userId)}`);
}

export async function promoteAdmin(userId: string): Promise<RoleChangeResponse> {
  return apiRequest<RoleChangeResponse>(`/api/admin/users/${encodeURIComponent(userId)}/promote-admin`, {
    method: 'PUT',
  });
}

export async function revokeAdmin(userId: string): Promise<RoleChangeResponse> {
  return apiRequest<RoleChangeResponse>(`/api/admin/users/${encodeURIComponent(userId)}/revoke-admin`, {
    method: 'PUT',
  });
}

// ---------- 健康规则 ----------

export async function fetchHealthRules(): Promise<HealthRulesResponse> {
  return apiRequest<HealthRulesResponse>('/api/admin/health_rules');
}

export async function saveHealthRule(payload: HealthRulePayload): Promise<{ rule: HealthRule }> {
  return apiRequest<{ rule: HealthRule }>('/api/admin/health_rules', {
    method: 'POST',
    body: payload,
  });
}

export async function deleteHealthRule(ruleId: number): Promise<{ deleted: boolean }> {
  return apiRequest<{ deleted: boolean }>(`/api/admin/health_rules/${ruleId}`, { method: 'DELETE' });
}

// ---------- 公共食谱（服务端作用域） ----------

export async function fetchServerRecipes(keyword?: string): Promise<RecipesResponse> {
  const params = new URLSearchParams({ scope: 'server' });
  if (keyword) params.set('keyword', keyword);
  return apiRequest<RecipesResponse>(`/api/recipes?${params.toString()}`);
}

export async function createServerRecipe(payload: RecipePayload): Promise<{ recipe: Recipe; created: boolean }> {
  return apiRequest<{ recipe: Recipe; created: boolean }>('/api/recipes', {
    method: 'POST',
    body: { ...payload, scope: 'server' },
  });
}

export async function updateServerRecipe(recipeId: number, payload: RecipePayload): Promise<{ recipe: Recipe }> {
  return apiRequest<{ recipe: Recipe }>(`/api/recipes/${recipeId}`, {
    method: 'PUT',
    body: { ...payload, scope: 'server' },
  });
}

export async function deleteServerRecipe(recipeId: number): Promise<{ deleted: boolean }> {
  return apiRequest<{ deleted: boolean }>(`/api/recipes/${recipeId}?scope=server`, { method: 'DELETE' });
}

export async function extractRecipeDraftFromImage(
  payload: { image_base64?: string; image_url?: string },
): Promise<AiRecipeDraftResponse> {
  return apiRequest<AiRecipeDraftResponse>('/api/ai/recipe-draft', {
    method: 'POST',
    body: payload,
  });
}

// ---------- 外部食谱来源 ----------

export async function fetchRecipeSources(): Promise<{ sources: RecipeSource[] }> {
  return apiRequest<{ sources: RecipeSource[] }>('/api/admin/recipe_sources');
}

export function updateRecipeSource(sourceId: number, payload: { enabled: boolean }) {
  return apiRequest<{ source: RecipeSource }>(`/api/admin/recipe_sources/${sourceId}`, { method: 'PATCH', body: payload });
}

const cook1cookPath = '/api/admin/recipe_sources/cook1cook';

export function submitCook1Cook(operation: 'today' | 'backfill' | 'agent', body: Record<string, string>) {
  return apiRequest<RecipeCrawlResult>(`${cook1cookPath}/${operation}`, { method: 'POST', body });
}

export function getCook1CookJob(id: number | 'latest') {
  return apiRequest<RecipeCrawlResult>(`${cook1cookPath}/jobs/${id}`);
}

export function controlCook1CookJob(id: number, action: 'pause' | 'resume' | 'stop') {
  return apiRequest<RecipeCrawlResult>(`${cook1cookPath}/jobs/${id}`, { method: 'POST', body: { action } });
}

export function fetchRecipeReviews(offset: number, limit: number) {
  return apiRequest<{ items: RecipeReview[]; total: number }>(`${cook1cookPath}/reviews?offset=${offset}&limit=${limit}`);
}

export function updateRecipeReview(id: number, payload: RecipePayload) {
  return apiRequest<{ recipe: RecipeReview }>(`${cook1cookPath}/reviews/${id}`, { method: 'PATCH', body: payload });
}

export function decideRecipeReviews(body: { action: 'approve' | 'reject'; ids: number[] }) {
  return apiRequest<{ count: number }>(`${cook1cookPath}/reviews`, { method: 'POST', body });
}

// ---------- 应用更新 ----------

export async function fetchAppUpdate(): Promise<AppUpdateResponse> {
  return apiRequest<AppUpdateResponse>('/api/admin/app-update');
}

export async function saveAppUpdate(payload: SaveAppUpdatePayload): Promise<AppUpdateResponse> {
  return apiRequest<AppUpdateResponse>('/api/admin/app-update', {
    method: 'PUT',
    body: payload,
  });
}

export async function revokeAppUpdate(): Promise<AppUpdateResponse> {
  return apiRequest<AppUpdateResponse>('/api/admin/app-update/revoke', { method: 'POST' });
}

// ---------- AI 多供应商号池 ----------

export async function fetchAiPool(): Promise<AiPoolOverview> {
  return apiRequest<AiPoolOverview>('/api/admin/ai/channels');
}

export async function createAiChannel(payload: {
  name: string;
  provider_type: AiProviderType;
  base_url: string;
  credential?: string;
}): Promise<{ channel: AiChannel }> {
  return apiRequest<{ channel: AiChannel }>('/api/admin/ai/channels', { method: 'POST', body: payload });
}

export async function updateAiChannel(channelId: number, payload: Partial<Pick<AiChannel, 'name' | 'base_url' | 'enabled'>> & { credential?: string }): Promise<void> {
  await apiRequest(`/api/admin/ai/channels/${channelId}`, { method: 'PATCH', body: payload });
}

export async function deleteAiChannel(channelId: number): Promise<{ deleted: boolean }> {
  return apiRequest<{ deleted: boolean }>(`/api/admin/ai/channels/${channelId}`, { method: 'DELETE' });
}

export async function rotateAiCredential(channelId: number, credential: string): Promise<void> {
  await apiRequest(`/api/admin/ai/channels/${channelId}/credential`, { method: 'PUT', body: { credential } });
}

export async function testAiChannel(channelId: number, deploymentId?: number): Promise<{ ok: boolean; latency_ms: number; model: string }> {
  return apiRequest(`/api/admin/ai/channels/${channelId}/test`, { method: 'POST', body: { deployment_id: deploymentId } });
}

export async function testAllAiChannels(capability?: AiCapability): Promise<AiBatchTestResponse> {
  return apiRequest<AiBatchTestResponse>('/api/admin/ai/channels/test-all', { method: 'POST', body: capability ? { capability } : {} });
}

export async function discoverAiChannelModels(channelId: number): Promise<AiModelDiscoveryResponse> {
  return apiRequest<AiModelDiscoveryResponse>(`/api/admin/ai/channels/${channelId}/models/discover`, { method: 'POST' });
}

export async function saveAiChannelDeployments(channelId: number, deployments: AiDeployment[]): Promise<void> {
  await apiRequest(`/api/admin/ai/channels/${channelId}/deployments`, { method: 'PUT', body: { deployments } });
}

export async function fetchAiUsage(days = 30): Promise<AiUsageResponse> {
  return apiRequest<AiUsageResponse>(`/api/admin/ai/usage?days=${days}`);
}
