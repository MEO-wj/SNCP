import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 本地开发时把 /api 代理到 Flask 后端，浏览器视角始终是同源请求，
// 刷新会话 Cookie（Path=/api/admin/auth）可以正常写入与携带。
// 需要直连服务器后端时，启动前设置 VITE_PROXY_TARGET=http://<服务器IP>:4420。
const proxyTarget = process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:4420';

export default defineConfig({
  // 生产环境由统一 Nginx 挂在 /admin/ 子路径下，构建时通过 VITE_BASE 注入。
  base: process.env.VITE_BASE || '/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: proxyTarget,
        changeOrigin: true,
      },
      // 食谱封面等上传资源（cover_url 是 /static/uploads/... 相对路径）
      '/static': {
        target: proxyTarget,
        changeOrigin: true,
      },
    },
  },
});
