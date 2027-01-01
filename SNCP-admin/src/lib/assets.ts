// 统一为 public 下的静态资源补齐 Vite base 前缀。
// 管理后台在生产环境挂载于 /admin/，直接写 /art/... 会请求到站点根路径而返回网页 HTML。
const BASE_PATH = import.meta.env.BASE_URL || '/';

export function assetUrl(path: string): string {
  const base = BASE_PATH.endsWith('/') ? BASE_PATH : `${BASE_PATH}/`;
  return `${base}${path.replace(/^\/+/, '')}`;
}
