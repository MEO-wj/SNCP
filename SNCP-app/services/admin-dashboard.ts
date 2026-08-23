// 管理员相关服务：App 内旧管理后台已下线（迁移至 SNCP-admin 独立 Web 后台），
// 此处仅保留 App 更新弹窗中管理员「撤销本次更新」所需的最小能力。

import { buildAuthHeaders, getApiBaseUrl } from '@/services/api';

export type AdminAppUpdateConfig = {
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

export type AdminAppUpdateResolved = {
  update_enabled: boolean;
  download_url: string | null;
  download_mode: string | null;
  download_name: string | null;
  message: string | null;
};

export type AdminAppUpdateResponse = {
  config: AdminAppUpdateConfig;
  resolved: AdminAppUpdateResolved;
  message?: string;
};

async function parseAdminResponse<T>(resp: Response, fallbackMessage: string) {
  if (!resp.ok) {
    const data = (await resp.json().catch(() => null)) as { error?: string } | null;
    throw new Error(data?.error || fallbackMessage);
  }
  return (await resp.json()) as T;
}

export async function revokeAdminAppUpdate(token: string) {
  let resp: Response;
  try {
    resp = await fetch(`${getApiBaseUrl()}/admin/app-update/revoke`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...buildAuthHeaders(token),
      },
    });
  } catch {
    throw new Error('无法连接后端服务，请检查服务器网络');
  }

  return parseAdminResponse<AdminAppUpdateResponse>(resp, '撤销更新失败');
}
