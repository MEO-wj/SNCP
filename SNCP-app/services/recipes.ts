import { buildAuthHeaders, getApiBaseUrl } from '@/services/api';
import type { Recipe } from '@/types/recipe';

async function recipeRequest<T>(token: string, path: string, method = 'GET', signal?: AbortSignal): Promise<T> {
  const resp = await fetch(`${getApiBaseUrl()}/recipes/${path}`, {
    method, signal, headers: buildAuthHeaders(token),
  });
  if (!resp.ok) throw new Error('食谱请求失败，请稍后重试');
  return resp.json();
}

export const fetchFavorites = (token: string) =>
  recipeRequest<{ recipes: Recipe[] }>(token, 'favorites');

export const recipeInterest = (token: string, id: number, method: 'POST' | 'PUT' | 'DELETE') =>
  recipeRequest<{ favorite: boolean }>(token, `${id}/interest`, method);

export const fetchRefillStatus = (token: string, job: number, signal: AbortSignal) =>
  recipeRequest<{ status: string; changed: boolean }>(token, `refill/${job}`, 'GET', signal);

export const fetchRecipe = (token: string, id: number) =>
  recipeRequest<{ recipe: Recipe }>(token, String(id));
