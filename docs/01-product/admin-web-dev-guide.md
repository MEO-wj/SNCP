# SNCP 独立 Web 管理后台开发指南（内部人员）

更新时间：2026-08-18  
适用范围：`SNCP-admin/`、`backend/routes/admin_auth.py`、`backend/services/admin_auth_service.py`

本文档面向内部开发/运维人员，说明独立 Web 管理后台的访问方式、开发环境、工程结构、会话机制和部署要求。设计来源见 [admin-web-ai-pool-design.md](./admin-web-ai-pool-design.md)。

## 1. 是什么

管理后台已从 Expo App 中拆出，形成独立 Web 应用 `SNCP-admin/`，**仅限内部人员**通过内网 IP、私有域名或受限公网域名访问。App 内旧管理入口与 `SNCP-app/app/admin/` 页面已下线，后端管理 API 保留。

## 2. 访问方式

| 环境 | 地址 | 说明 |
| --- | --- | --- |
| 本地开发 | `http://localhost:5173` | Vite dev server，`/api` 代理到本机 `127.0.0.1:4420` |
| 内网部署 | `http://<内网IP>`（如 `http://192.168.1.10`） | 推荐 Docker 一键部署：`docker compose -f backend/docker-compose.yml up -d --build`；Nginx 容器托管 `dist/` 并同源反代 `/api`（见 §8） |
| 生产 | 私有域名 / 受限公网域名 | 必须 HTTPS，内网可用组织内部 CA 证书 |

## 3. 登录与会话机制

- 使用 `admin + ADMIN_PASSWORD`（后端 `.env`）或配置了 `ADMIN_PHONES` 的手机号登录。
- 后台 Access Token 与 App Token 使用**不同 audience**（`admin` / `app`），Access Token 默认 15 分钟，只保存在浏览器内存。
- 刷新令牌存于 **HttpOnly Cookie**（`sncp_admin_refresh`），`Path=/api/admin/auth`、`SameSite=Lax`，App 无法读取；默认 8 小时。
- 页面刷新后由 `POST /api/admin/auth/refresh` 自动恢复会话；非管理员登录返回 403，不会签发后台令牌。
- 后台写接口校验 `Origin`：同源请求放行，跨源请求必须命中 `ADMIN_ALLOWED_ORIGINS`。

相关接口：

| 方法与路径 | 行为 |
| --- | --- |
| `POST /api/admin/auth/login` | 校验账号与角色，设置刷新 Cookie，返回短期 Access Token |
| `GET /api/admin/auth/session` | 用 Access Token 返回当前管理员与权限 |
| `POST /api/admin/auth/refresh` | 轮换后台刷新会话并返回新的 Access Token |
| `POST /api/admin/auth/logout` | 撤销后台刷新会话并清理 Cookie |

## 4. 功能范围（阶段 1 + 2）

| 模块 | 页面 | 路由 |
| --- | --- | --- |
| 登录 | 管理员登录 | `/login` |
| 总览 | 运营总览 | `/` |
| 用户 | 用户列表 / 用户详情 | `/users`、`/users/:userId` |
| 内容运营 | 健康规则 | `/health-rules` |
| 内容运营 | 公共食谱 | `/recipes` |
| 内容运营 | 应用更新 | `/app-update` |

尚未实施（阶段 3）：AI 渠道号池、用量日志、审计日志、活动事件。App 内旧后台已提前下线，因此当前 Web 后台必须与旧后台功能对等（总览、用户、健康规则、公共食谱、应用更新）。

## 5. 本地开发

前提：Flask 后端已在本机 `127.0.0.1:4420` 启动（`cd backend && uv run python app.py`）。

```bash
cd SNCP-admin
npm install
npm run dev
```

浏览器打开 `http://localhost:5173`。Vite 会把 `/api` 代理到后端，浏览器视角始终同源，Cookie 会话可正常工作。

## 6. 工程结构

```text
SNCP-admin/
├── deploy/nginx.conf       # 内网部署的 Nginx 配置（静态托管 + /api 反代）
├── public/                 # favicon 等静态资源
├── src/
│   ├── api/
│   │   ├── client.ts       # 内存令牌 + 401 自动刷新 + 会话恢复
│   │   ├── auth.ts         # 后台认证接口
│   │   └── admin.ts        # 业务接口（总览/用户/规则/食谱/更新）
│   ├── components/
│   │   ├── AppShell.tsx    # 侧栏 + 顶栏 + 登出
│   │   ├── RequireAuth.tsx # 受保护路由守卫（Cookie 恢复会话）
│   │   └── ui.tsx          # 卡片/按钮/表格/分页/对话框
│   ├── lib/format.ts       # 数字与日期格式化
│   ├── pages/              # 各业务页面
│   ├── types.ts            # 接口类型
│   ├── theme.css           # 视觉规范（暖白/主橙/玫红/石色）
│   └── main.tsx / App.tsx  # 入口与路由
└── package.json
```

## 7. 本地验证命令

```bash
npm run lint
npm run typecheck
npm run build
```

禁止以远程 CI 代替本地验证。

## 8. 构建与部署

### 方式一：Docker 一键部署（推荐）

后端（PostgreSQL + Redis + Flask）与管理后台（Nginx）均已容器化，一条命令启动：

```bash
# 服务器上（需 Docker + compose 插件）
git clone <仓库地址> && cd SNCP

# 1. 准备 backend/.env（参照 backend/.env.example；关键项见下）
# 2. 国内网络可选：在 backend/.env 中加 NPM_REGISTRY=https://registry.npmmirror.com
docker compose -f backend/docker-compose.yml up -d --build
```

访问 `http://<服务器IP>/` 即管理后台；`/api` 由容器内 Nginx 同源反代到 Flask（`backend:4420`），浏览器视角无跨域，刷新会话 Cookie（`Path=/api/admin/auth`）与 Origin 守卫均按同源处理。

服务器 `backend/.env` 关键配置：

| 配置项 | 说明 |
| --- | --- |
| `DATABASE_URL` | 指向 compose 内数据库，如 `postgresql://sncp:<密码>@db:5432/sncp` |
| `REDIS_HOST` / `REDIS_PORT` | compose 内为 `redis` / `6379` |
| `ADMIN_COOKIE_SECURE` | HTTP 部署保持 `false`；启用 HTTPS 后置 `true` |
| `ADMIN_ALLOWED_ORIGINS` | 同源反代可保持默认；跨源部署时加入后台正式来源 |
| `NPM_REGISTRY` | 可选，构建 admin 镜像时 npm 源，国内可设 `https://registry.npmmirror.com` |
| `ADMIN_PORT` | 管理后台对外端口，默认 `8080`；建议改为不常见高位端口（如 `38650`）降低被扫描概率 |

### 方式二：宿主机 Nginx（备选）

```bash
npm run build        # 产出 dist/
```

把 `dist/` 与 `SNCP-admin/deploy/nginx.conf` 放到服务器 Nginx（配置文件内 `proxy_pass` 改为 `http://127.0.0.1:4420`），后端仍用 Docker 或直接运行。

### 两种方式共同要点

- 只暴露 Nginx 入口；PostgreSQL、Redis、Flask 端口不得直接暴露。
- 生产环境必须 HTTPS，并把后端 `ADMIN_COOKIE_SECURE` 置为 `true`。
- 跨源部署时把后台正式来源加入 `ADMIN_ALLOWED_ORIGINS`；同源反代可保持默认。
- 入口通过 VPN / 私有 DNS / 主机防火墙 / 反代白名单限制。

## 9. 与设计文档的差异说明

相对 `admin-web-ai-pool-design.md` 的阶段性差异：

- 阶段 1+2 已实施；**阶段 4（App 旧后台下线）按需求提前执行**，App 内不再保留管理入口。
- 认证按文档实现了独立 audience 与 HttpOnly Cookie；`/api/admin` 数据接口同时接受 `app` 与 `admin` audience 的令牌（App 更新弹窗的管理员撤销仍需用 App 令牌调用）。
- 表格暂用原生 HTML 表格（未引入 TanStack Table）、对话框用原生 `<dialog>`（未引入 Radix），待阶段 3 交互复杂化后再评估引入。
- 总览接口 `GET /api/admin/overview` 沿用现有 `get_dashboard_snapshot` 统计口径（用户/活跃/AI/额度/7 日趋势），渠道健康属于阶段 3。
- 用户列表接口 `GET /api/admin/users` 按文档分页契约返回 `{items, pagination}`，支持 `q`/`role`/`active_from`/`active_to` 筛选。

## 10. 相关文档

- [admin-web-ai-pool-design.md](./admin-web-ai-pool-design.md)：完整设计与阶段规划
- [`SNCP-admin/README.md`](../../SNCP-admin/README.md)：工程说明
- [`../api_documentation.md`](../api_documentation.md)：接口清单
