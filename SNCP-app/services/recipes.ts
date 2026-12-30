import { buildAuthHeaders, getApiBaseUrl } from '@/services/api';
import type { Recipe } from '@/types/recipe';

async function recipeRequest<T>(token: string, path: string, method = 'GET', signal?: AbortSignal): Promise<T> {
  const resp = await fetch(`${getApiBaseUrl()}/recipes/${path}`, {
    method, signal, headers: buildAuthHeaders(token),
  });
  if (!resp.ok) throw new Error('食谱请求失败，请稍后重试');
  return resp.json();
}

export async function fetchFavorites(token: string, signal?: AbortSignal) {
  // 快速返回列表时，等待刚才的收藏写入完成，避免展示旧数据。
  await Promise.allSettled(pendingFavorites);
  return recipeRequest<{ recipes: Recipe[] }>(token, 'favorites', 'GET', signal);
}

const pendingFavorites = new Set<Promise<{ favorite: boolean }>>();

export async function recipeInterest(token: string, id: number, method: 'POST' | 'PUT' | 'DELETE') {
  const request = recipeRequest<{ favorite: boolean }>(token, `${id}/interest`, method);
  if (method === 'POST') return request;
  pendingFavorites.add(request);
  try {
    return await request;
  } finally {
    pendingFavorites.delete(request);
  }
}

export const fetchRefillStatus = (token: string, job: number, signal: AbortSignal) =>
  recipeRequest<{ status: string; changed: boolean }>(token, `refill/${job}`, 'GET', signal);

export const fetchRecipe = (token: string, id: number) =>
  recipeRequest<{ recipe: Recipe }>(token, String(id));
