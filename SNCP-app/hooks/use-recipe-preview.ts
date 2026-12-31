import { useCallback, useState } from 'react';
import { useFocusEffect } from 'expo-router';

import { mapLibraryRecipesToPosts, type RecipePost } from '@/services/recipe-posts';
import { fetchRefillStatus } from '@/services/recipes';

const remoteSearch = '正在联网远程搜索';

export function useRecipePreview(token: string | null, job?: number) {
  const [previews, setPreviews] = useState<RecipePost[]>([]);
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');

  // 进入详情后暂停轮询，返回时重新检查权限和审核状态。
  useFocusEffect(useCallback(() => {
    setError('');
    setPreviews([]);
    setStatus('');
    if (!token || !job) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer: ReturnType<typeof setTimeout>;
    let expiry: ReturnType<typeof setTimeout>;
    // 每次聚焦都重新鉴权。轮询期间只复用本次任务已收到的封面，仍以服务端最新审核结果为准。
    const covers = new Map<number, string>();
    const deadline = Date.now() + 5 * 60_000;
    async function poll(auth: string, id: number) {
      try {
        const state = await fetchRefillStatus(auth, id, signal, [...covers.keys()]);
        if (signal.aborted) return;
        const rows = (state.previews ?? []).flatMap(item => {
          if (!item.review_id) return [];
          const cover = item.cover_url || covers.get(item.review_id);
          if (!cover) return [];
          return [{ ...item, cover_url: cover, review_id: item.review_id }];
        });
        covers.clear();
        for (const row of rows) covers.set(row.review_id, row.cover_url);
        setPreviews(mapLibraryRecipesToPosts(rows));
        clearTimeout(expiry);
        if (state.expires_in != null) {
          expiry = setTimeout(() => {
            covers.clear();
            setPreviews([]);
          }, state.expires_in * 1000);
        }
        if (state.status === 'queued' || state.status === 'running') {
          if (Date.now() < deadline) {
            const message = state.message;
            setStatus(message === remoteSearch || message === '正在筛选食谱' ? message : '正在思考中');
            timer = setTimeout(() => void poll(auth, id), 2000);
            return;
          }
          setError('联网搜索仍在进行，请稍后重试。');
        } else if (state.status === 'failed') {
          setError('联网搜索暂不可用，请稍后重试。');
        }
      } catch {
        if (!signal.aborted) setError('联网搜索暂不可用，请稍后重试。');
      }
      if (!signal.aborted) setStatus('');
    }
    setStatus('正在思考中');
    void poll(token, job);
    return () => {
      controller.abort();
      clearTimeout(timer);
      clearTimeout(expiry);
    };
  }, [job, token]));

  return { previews, status, error };
}
