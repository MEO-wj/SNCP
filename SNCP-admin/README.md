# SNCP 独立 Web 管理后台

从 Expo App 中拆分出来的管理后台，面向**内部人员**，通过内网 IP、私有域名或受限公网域名访问。设计文档见 `docs/01-product/admin-web-ai-pool-design.md`。

## 技术栈

- React 18 + TypeScript + Vite（静态构建，无 SSR）
- React Router（登录页 / 受保护布局 / 业务页面路由）
- TanStack Query（接口缓存、失败重试、变更失效）
- Recharts（活跃趋势、AI 调用趋势图）

## 功能范围（阶段 1 + 2）

| 模块 | 页面 | 说明 |
| --- | --- | --- |
| 登录 | 管理员登录 | 账号密码 + 独立 audience 的 Access Token + HttpOnly Cookie 刷新会话 |
| 总览 | 运营总览 | 用户、活跃、本地 AI 用量与 7 日趋势 |
| 用户 | 用户列表 / 用户详情 | 关键字、角色筛选、分页；健康档案、营养目标、角色管理 |
| 内容运营 | 健康规则 | 禁忌食材与建议的增删改查 |
| 内容运营 | 公共食谱 | 服务器食谱库的新增、编辑、删除 |
| 内容运营 | 应用更新 | 安卓 APK 发布配置与撤销 |

App 内旧管理后台已下线，用户角色展示与后端管理 API 保留。

## 本地开发

前提：Flask 后端已在本机 `127.0.0.1:4420` 启动（`cd backend && uv run python app.py`）。

```bash
npm install
npm run dev        # http://localhost:5173，/api 由 Vite 代理到 4420
```

浏览器访问 `http://localhost:5173`，用 `admin + ADMIN_PASSWORD` 或管理员手机号登录。

## 本地验证

```bash
npm run lint        # ESLint
npm run typecheck   # tsc --noEmit
npm run build       # typecheck + vite build（输出 dist/）
```

## 构建与部署（内网）

### Docker 一键部署（推荐）

与后端共用一套编排，一条命令启动（详情见 `docs/01-product/admin-web-dev-guide.md` §8）：

```bash
cd SNCP
docker compose -f backend/docker-compose.yml up -d --build   # 含本应用的 admin 服务
```

本目录的 `Dockerfile` 负责 node 构建 `dist/` 并交给 Nginx 托管、同源反代 `/api` 到 Flask；国内网络可在 `backend/.env` 加 `NPM_REGISTRY=https://registry.npmmirror.com`。

### 宿主机 Nginx（备选）

```bash
npm run build
```

把 `dist/` 部署到内网服务器，按 `deploy/nginx.conf` 配置 Nginx：托管静态文件并把 `/api` 同源反代到 Flask（宿主机时把 `proxy_pass` 改为 `http://127.0.0.1:4420`）。生产环境必须启用 HTTPS 并设置：

```env
# backend/.env
ADMIN_COOKIE_SECURE=true
ADMIN_ALLOWED_ORIGINS=http://<内网IP或域名>   # 跨源时才需要；同源反代可留默认
```

## 会话与安全说明

- 后台 Access Token 默认 15 分钟，只保存在浏览器内存；页面刷新后由 `/api/admin/auth/refresh` 用 HttpOnly Cookie 恢复。
- 刷新 Cookie `Path=/api/admin/auth`，SameSite=Lax，App 无法读取。
- 只有 `admin` / `webmaster` 角色能建立后台会话；非管理员登录返回 403。
- 后台写接口会校验 `Origin`：同源请求放行，跨源请求必须命中 `ADMIN_ALLOWED_ORIGINS`。
