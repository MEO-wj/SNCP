import { getUserProfileRaw, setUserProfileRaw } from '@/storage/auth-storage';
import { buildAuthHeaders, getApiBaseUrl } from '@/services/api';
import type { HealthProfile } from '@/types/profile';

export async function fetchProfile(token: string) {
  const resp = await fetch(`${getApiBaseUrl()}/profile`, {
    headers: {
      'Content-Type': 'application/json',
      ...buildAuthHeaders(token),
    },
  });
  if (!resp.ok) {
    throw new Error('获取档案失败');
  }
  return (await resp.json()) as { profile: HealthProfile };
}

export async function updateProfile(payload: HealthProfile, token: string) {
  const resp = await fetch(`${getApiBaseUrl()}/profile`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      ...buildAuthHeaders(token),
    },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    throw new Error('更新档案失败');
  }
  const result = (await resp.json()) as { profile: HealthProfile & { user_id?: string }; avatar_url?: string };
  if (result.avatar_url) {
    const raw = await getUserProfileRaw();
    if (!raw) return result;
    let account;
    try {
      account = JSON.parse(raw);
    } catch {
      return result;
    }
    if (account?.id && account.id === result.profile.user_id) {
      await setUserProfileRaw(JSON.stringify({ ...account, avatar_url: result.avatar_url }));
    }
  }
  return result;
}
