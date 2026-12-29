import { buildAuthHeaders, getApiBaseUrl } from '@/services/api';

async function buildApiError(resp: Response, fallbackMessage: string): Promise<never> {
  let message = fallbackMessage;
  try {
    const raw = (await resp.text()).trim();
    if (raw) {
      const payload = JSON.parse(raw) as { error?: string; message?: string };
      message = payload.error || payload.message || fallbackMessage;
    }
  } catch {
    message = fallbackMessage;
  }
  throw new Error(message);
}

async function parseJsonResponse<T>(resp: Response, fallbackMessage: string): Promise<T> {
  const raw = (await resp.text()).trim();
  if (!raw) {
    throw new Error(`${fallbackMessage}：服务返回空响应`);
  }

  try {
    return JSON.parse(raw) as T;
  } catch {
    throw new Error(`${fallbackMessage}：服务返回的不是有效 JSON`);
  }
}

export const mealLabels = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐', snack: '加餐' } as const;
export type MealType = keyof typeof mealLabels;

export async function createMeal(payload: Record<string, unknown> & { meal_type: MealType }, token: string) {
  let resp: Response;
  try {
    resp = await fetch(`${getApiBaseUrl()}/meals`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...buildAuthHeaders(token),
      },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new Error('无法连接后端服务，请检查服务器网络');
  }

  if (resp.status === 405 || resp.status === 404) {
    throw new Error('服务端当前未部署餐次保存接口');
  }

  if (!resp.ok) {
    await buildApiError(resp, resp.status >= 500 ? '服务端保存餐次失败，请检查后端日志' : '创建餐次失败');
  }

  return parseJsonResponse<{ meal_id: number; created: boolean }>(resp, '创建餐次失败');
}

export async function deleteMeals(token: string, ids: number[]) {
  const response = await fetch(`${getApiBaseUrl()}/meals`, {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json', ...buildAuthHeaders(token) },
    body: JSON.stringify({ meal_ids: ids }),
  });
  if (!response.ok) await buildApiError(response, '未能删除餐食记录，请稍后重试');
  const result = await parseJsonResponse<{ deleted: number }>(response, '无法确认删除结果');
  if (result.deleted !== ids.length) throw new Error('请刷新后核对餐食记录');
}

export type MealRecordItem = {
  food_name: string | null;
  food_category: string | null;
  weight_g: number | null;
  source: string | null;
  nutrition: Record<string, number | null | undefined>;
};

export type MealRecord = {
  meal_id: number;
  meal_type: MealType;
  eaten_at: string;
  local_time?: string;
  note: string | null;
  totals?: Record<'calories' | 'protein' | 'fat' | 'carbs', number> | null;
  items: MealRecordItem[];
};

export type MealDay = {
  date: string;
  meals: number;
  totals: Record<'calories' | 'protein' | 'fat' | 'carbs', number> | null;
  records?: MealRecord[];
};

export async function getMealTrend(token: string, week: number, signal: AbortSignal) {
  const response = await fetch(`${getApiBaseUrl()}/meals/trend?week=${week}`, {
    headers: buildAuthHeaders(token),
    signal,
  });
  if (!response.ok) await buildApiError(response, '暂时无法加载饮食趋势');
  const { days } = await parseJsonResponse<{ days: MealDay[] }>(response, '趋势加载失败');
  if (!Array.isArray(days) || days.length !== 7) throw new Error('趋势数据不完整');
  return days;
}
