// API 客户端：Access Token 只保存在内存，刷新会话由 HttpOnly Cookie 承载。
// 请求遇到 401 时先尝试通过 /api/admin/auth/refresh 轮换会话并重放一次；
// 刷新失败则清空会话，页面守卫会跳转回登录页。

import type { AdminSessionUser } from '../types';

const API_BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '').replace(/\/+$/, '');

let accessToken: string | null = null;
let sessionUser: AdminSessionUser | null = null;

type AuthListener = () => void;
const listeners = new Set<AuthListener>();

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function getSessionUser(): AdminSessionUser | null {
  return sessionUser;
}

export function setSession(token: string | null, user?: AdminSessionUser | null): void {
  accessToken = token;
  if (user) {
    sessionUser = user;
  }
  emitAuthChange();
}

export function clearSession(): void {
  accessToken = null;
  sessionUser = null;
  emitAuthChange();
}

export function subscribeAuth(listener: AuthListener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function emitAuthChange(): void {
  listeners.forEach((listener) => listener());
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function parseError(resp: Response): Promise<ApiError> {
  let message = `请求失败（${resp.status}）`;
  try {
    const data = (await resp.json()) as { error?: string };
    if (data?.error) {
      message = data.error;
    }
  } catch {
    // 非 JSON 响应保持默认提示
  }
  return new ApiError(message, resp.status);
}

// 刷新令牌只允许一个请求在途：并发 401 或 StrictMode 双执行时，
// 多个 refresh 同时轮换同一个 Cookie 会互相撤销会话，导致被踢下线。
let refreshInFlight: Promise<boolean> | null = null;

async function doRefreshSession(): Promise<boolean> {
  try {
    const resp = await fetch(apiUrl('/api/admin/auth/refresh'), {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
    });
    if (!resp.ok) {
      return false;
    }
    const data = (await resp.json()) as { access_token: string; user: AdminSessionUser };
    accessToken = data.access_token;
    sessionUser = data.user;
    emitAuthChange();
    return true;
  } catch {
    return false;
  }
}

export async function refreshSession(): Promise<boolean> {
  if (refreshInFlight) {
    return refreshInFlight;
  }
  refreshInFlight = doRefreshSession();
  try {
    return await refreshInFlight;
  } finally {
    refreshInFlight = null;
  }
}

type RequestOptions = {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
};

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, headers } = options;

  const doFetch = (token: string | null): Promise<Response> =>
    fetch(apiUrl(path), {
      method,
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });

  let resp = await doFetch(accessToken);
  if (resp.status === 401 && accessToken) {
    const refreshed = await refreshSession();
    if (refreshed) {
      resp = await doFetch(accessToken);
    } else {
      clearSession();
      throw new ApiError('登录已过期，请重新登录', 401);
    }
  }

  if (!resp.ok) {
    throw await parseError(resp);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}
