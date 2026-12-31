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
  await waitForRecipeInteractions();
  return recipeRequest<{ recipes: Recipe[] }>(token, 'favorites', 'GET', signal);
}

const pendingInteractions = new Set<Promise<{ favorite: boolean }>>();

export function waitForRecipeInteractions() {
  return Promise.allSettled(pendingInteractions);
}

export async function recipeInterest(token: string, id: number, method: 'POST' | 'PUT' | 'DELETE') {
  const request = recipeRequest<{ favorite: boolean }>(token, `${id}/interest`, method);
  pendingInteractions.add(request);
  try {
    return await request;
  } finally {
    pendingInteractions.delete(request);
  }
}

export function fetchRefillStatus(token: string, job: number, signal: AbortSignal, covers: number[]) {
  const query = covers.map(id => `cover=${id}`).join('&');
  return recipeRequest<{ status: string; message?: string; previews?: Recipe[]; expires_in?: number }>(
    token, `refill/${job}${query ? '?' + query : ''}`, 'GET', signal,
  );
}

export const fetchRecipe = (token: string, id: number) =>
  recipeRequest<{ recipe: Recipe }>(token, String(id));
