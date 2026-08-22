// 后台认证接口：登录、登出。会话恢复走 /refresh（HttpOnly Cookie 承载刷新令牌），
// 不再单独调用 /session。

import { apiRequest } from './client';
import type { AdminLoginResponse } from '../types';

export async function login(identifier: string, password: string): Promise<AdminLoginResponse> {
  return apiRequest<AdminLoginResponse>('/api/admin/auth/login', {
    method: 'POST',
    body: { account: identifier, password },
  });
}

export async function logout(): Promise<void> {
  await apiRequest<{ message: string }>('/api/admin/auth/logout', { method: 'POST' });
}
