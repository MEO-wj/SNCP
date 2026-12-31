# 拧心食伴管理后台

从 Expo App 中拆分出来的管理后台，面向**内部人员**，通过内网 IP、私有域名或受限公网域名访问。

## 技术栈

- React 18 + TypeScript + Vite（静态构建，无 SSR）
- React Router（登录页 / 受保护布局 / 业务页面路由）
- TanStack Query（接口缓存、失败重试、变更失效）
- Recharts（活跃趋势、AI 调用趋势图）

## 功能范围（阶段 1 + 2）

| 模块 | 页面 | 说明 |
| --- | --- | --- |
| 登录 | 管理员登录 | 账号密码 + 独立 audience 的 Access Token + HttpOnly Cookie 刷新会话 |
| 总览 | 运营总览 | 活跃用户、模型调用和 Token 趋势、今日用量分布 |
| 用户 | 用户列表 / 用户详情 | 关键字、角色筛选、分页；基本资料、健康与饮食偏好、角色管理 |
| 内容运营 | 健康规则 | 禁忌食材与建议的增删改查 |
| 内容运营 | 公共食谱 | 双视图、识图回填、智能采集和人工审核 |
| 模型服务 | AI 号池 | 文本、视觉和向量渠道，路由参数与用量 |
| 内容运营 | 应用更新 | APK / HBC 拖拽上传、进度及取消、发布与独立撤销（[部署说明](../backend/README.md#通过后台发布-android-更新)） |

App 内旧管理后台已下线，用户角色展示与后端管理 API 保留。

## 采集与审核

在「公共食谱」输入「采集 100 道中式家常菜」或「把食谱库补到 5000 道」。自然语言指令使用后台已配置的文本模型。进度条统计已送审数量，补足总量时会扣除已有食谱与待审核新增候选。任务可以暂停、继续或停止。停止后已送审内容保留。

在「待审核」中查看封面、食材与步骤，编辑后保存仍需审批。可单条处理或勾选本页批量通过、驳回。只有通过审核的食谱才进入正式库。若驳回后仍有缺口，可再次提交补足总量指令。

任务轮询和审批后的列表更新复用 TanStack Query v5 的 [useQuery](https://tanstack.com/query/latest/docs/framework/react/reference/useQuery) 与[变更后的缓存失效](https://tanstack.com/query/latest/docs/framework/react/guides/invalidations-from-mutations)。

## 视觉与头像

界面参考根目录的 [Butter Hatch 规范](../DESIGN.md) 和[后台设计稿](../docs/butter-hatch/admin/index.html)。主题变量放在 `src/tokens.css`，页头插画放在 `public/art`。动效使用现有 Motion 和 CSS，跟随设备的减少动态效果设置。

注册时可选填性别，保存到健康档案。后端按账号随机 UUID 从对应的三张默认头像中选一张，未填写或选择其他时使用中性头像。上传头像始终优先。登录、注册、用户列表和详情均使用 `avatar_url`。部署后端时需要包含 `backend/assets/avatars`，无需迁移数据。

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

与后端共用一套编排，一条命令启动：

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
