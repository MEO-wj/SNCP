import type { UpdateFile } from '../types';
import { apiRequest, apiUrl, clearSession, getAccessToken, refreshSession } from './client';

const endpoint = '/api/admin/app-update';

export function publishHbc(body: { digest: string; name: string; runtime: string; notes: string }) {
  return apiRequest(endpoint + '/hbc', { method: 'PUT', body });
}

export function revokeHbc() {
  return apiRequest(endpoint + '/hbc', { method: 'DELETE' });
}

export async function uploadUpdate(file: File, signal: AbortSignal, progress: (percent: number) => void) {
  const body = new FormData();
  body.append('file', file);
  // 浏览器 fetch 不提供请求体发送进度，沿用后台的会话刷新机制。
  function send() {
    return new Promise<XMLHttpRequest>((resolve, reject) => {
      signal.throwIfAborted();
      const xhr = new XMLHttpRequest();
      const cancel = () => xhr.abort();
      xhr.open('POST', apiUrl(endpoint + '/upload'));
      xhr.withCredentials = true;
      xhr.responseType = 'json';
      xhr.setRequestHeader('Authorization', 'Bearer ' + getAccessToken());
      xhr.upload.onprogress = event => {
        if (event.lengthComputable) progress(Math.floor(event.loaded / event.total * 100));
      };
      xhr.onload = () => resolve(xhr);
      xhr.onerror = () => reject(new Error('上传中断，请检查网络后重试'));
      xhr.onabort = () => reject(new Error('已取消上传'));
      xhr.onloadend = () => signal.removeEventListener('abort', cancel);
      signal.addEventListener('abort', cancel);
      xhr.send(body);
    });
  }
  let xhr = await send();
  if (xhr.status === 401 && getAccessToken()) {
    if (!await refreshSession()) {
      clearSession();
      throw new Error('登录已过期');
    }
    progress(0);
    xhr = await send();
  }
  if (xhr.status === 413) throw new Error('超出服务器上传限制，请检查文件大小或代理配置');
  if (xhr.status !== 201 || !xhr.response?.digest) {
    throw new Error(xhr.response?.error || '上传失败，请重试');
  }
  return xhr.response as UpdateFile;
}
