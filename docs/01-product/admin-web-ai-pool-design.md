# SNCP 独立 Web 管理后台与 AI API 号池设计

更新时间：2026-08-18  
状态：阶段 1-4 已实施（独立后台、专用认证、AI API 号池、App 旧后台下线）  
适用范围：`SNCP-admin/`、`backend/`、现有 Expo 管理页面迁移

## 1. 文档目的

本文档定义 SNCP 独立 Web 管理后台以及文本/视觉 AI API 号池的产品边界、技术架构、权限、数据结构、接口契约、安全要求、迁移方式和验收标准。

实施进度：独立后台、管理功能迁移、App 旧后台下线和 AI API 号池均已完成。号池支持智谱、MiniMax、DeepSeek、OpenAI 和通用 OpenAI 兼容渠道。开发与部署细节见 [admin-web-dev-guide.md](./admin-web-dev-guide.md)。

## 2. 目标与边界

### 2.1 目标

- 将管理后台从 Expo App 中拆出，形成独立的 Web 应用，通过内部 IP、私有域名或受限公网域名访问。
- 只有具备 `admin` 或 `webmaster` 角色的账号可以建立后台会话。
- 迁移当前用户、健康规则、公共食谱和应用更新管理能力。
- 增加用户资料查询、关键活跃事件、活跃趋势和管理员审计。
- 将多个合法持有的供应商 API Key 组成文本池和视觉池，为 SNCP 业务统一提供模型能力。
- 统一记录渠道、模型、请求状态、延迟和供应商实际返回的 Token 用量。
- 后台和 App 均不感知具体上游密钥，密钥不得通过 API、浏览器存储或日志泄露。

### 2.2 本期不做

- 不向第三方出售或分发 API，不实现充值、计费、兑换码和多租户售卖。
- 不保存 AI 提示词、图片、模型完整回复、用户餐食内容或健康资料快照到活跃事件表。
- 不自动抓取供应商余额；供应商额度由管理员人工配置。
- 不枚举所有模型供应商，只提供常用预设和通用 OpenAI 兼容项。
- 不在第一期增加 MFA、SSO 或新的运维角色；可在独立后台稳定后另行评估。

## 3. 当前实现与问题

### 3.1 当前管理能力

- 管理后台已拆分为独立 Web 应用 `SNCP-admin/`（Vite React），App 内旧管理页面已下线。
- 后端管理接口位于 `backend/routes/admin.py`，包含看板、用户详情、管理员角色、健康规则和应用更新接口；后台认证位于 `backend/routes/admin_auth.py`。
- 公共食谱沿用 `/api/recipes` 的服务端作用域逻辑。
- `admin` 和 `webmaster` 均可访问管理数据，只有 `webmaster` 可以授予或撤销管理员角色。

### 3.2 当前统计和 AI 能力

- `ai_usage_logs` 记录用户、端点、供应商、模型、类型和 Token，但无法区分具体渠道、失败尝试、延迟和后台测试。
- 旧版管理看板混入了写死的全局额度和历史剩余量基线，不能代表真实号池状态，现已下线该口径。
- `AIService` 主要通过单一智谱配置或外部固定 URL 调用模型，缺少动态渠道、加权选路、熔断和统一回退。
- `/api/auth/activity` 只更新 `users.last_seen_at`，没有可查询的事件明细。
- 数据库仍由 `backend/db.py::init_db()` 幂等建表，本设计继续遵守该模式，不在本期额外引入迁移框架。

## 4. 总体架构

```mermaid
flowchart LR
    B["管理员浏览器"] -->|"HTTPS"| N["Nginx / 受限入口"]
    N -->|"静态文件"| W["SNCP-admin\nVite React"]
    N -->|"同源 /api 反代"| F["Flask API"]
    A["SNCP Expo App"] -->|"HTTPS /api"| F
    F --> AU["后台认证与权限"]
    F --> AD["管理查询与审计"]
    F --> GW["AI Gateway Service"]
    GW --> T["OpenAI 兼容传输层"]
    T --> Z["智谱渠道"]
    T --> M["MiniMax 渠道"]
    T --> D["DeepSeek 渠道"]
    T --> O["OpenAI 渠道"]
    T --> C["通用兼容渠道"]
    F --> P[("PostgreSQL")]
    F --> R[("Redis")]
    GW --> P
    GW --> R
```

### 4.1 独立 Web 应用

在仓库根目录新增 `SNCP-admin/`（✅ 已创建）：

- React + TypeScript + Vite：构建静态后台，不引入不需要的 SSR。
- React Router：负责登录页、受保护布局和业务页面路由。
- TanStack Query：管理接口缓存、刷新、失败重试和变更后的失效更新。
- Recharts：实现活跃趋势、调用趋势和 Token 趋势。
- 表格使用原生 HTML 表格，对话框使用原生 `<dialog>`，保持依赖轻量和键盘可访问性。
- Nginx：托管 `dist/` 并将 `/api` 同源反向代理到 Flask（配置见 `SNCP-admin/deploy/nginx.conf`）。

### 4.2 后端职责拆分

- `AdminAuthService`：后台登录、刷新、退出和角色门禁。
- `AdminDashboardService`：总览、用户、事件和用量聚合。
- `AiChannelService`：渠道、凭据、部署、额度、测试和归档。
- `AiGatewayService`：基于各供应商官方 OpenAI 兼容协议完成选路、回退、冷却和用量写入。
- `ActivityEventService`：记录无敏感业务内容的关键事件，并同步每日聚合。
- `AdminAuditService`：记录管理员敏感操作，统一脱敏。

路由层只做参数解析、权限检查和响应转换；数据库访问继续放在 repository 层。

## 5. 信息架构与 UI 规范

### 5.1 页面清单

| 一级模块 | 页面 | 核心能力 |
| --- | --- | --- |
| 登录 | 管理员登录 | 账号密码、错误提示、会话恢复 |
| 总览 | 运营总览 | 总用户、日活、30 日活跃、AI 调用、Token、渠道健康、趋势图 |
| 用户 | 用户列表 | 关键字、角色、活跃日期筛选、分页 |
| 用户 | 用户详情 | 账号、角色、健康档案、营养目标、记餐/AI 统计、活跃事件 |
| AI 运营 | 渠道管理 | 新建、编辑、测试、启停、归档、轮换密钥 |
| AI 运营 | 模型池 | 文本池、视觉池、上游模型、优先级、权重、额度 |
| AI 运营 | 用量日志 | 渠道、模型、来源、状态、Token、延迟、日期筛选 |
| 内容运营 | 健康规则 | 迁移现有查询、新增、编辑和删除 |
| 内容运营 | 公共食谱 | 迁移现有公共食谱维护 |
| 内容运营 | 应用更新 | 迁移版本、强制更新、下载地址和撤销能力 |
| 系统 | 审计日志 | 登录、角色、渠道、密钥、测试、启停和归档记录 |

### 5.2 视觉规范

- 复用 SNCP `palette.ts` 的暖白 `#FFF7F0`、主橙 `#FF8C42`、玫红 `#EF476F` 和石色文字体系。
- 页面背景使用暖白或深色暖灰；卡片圆角 20px，输入框和按钮圆角 14–16px。
- 桌面端采用固定侧栏、顶部上下文栏和内容网格；窄屏折叠侧栏，但不把后台设计成手机 App 布局。
- 玻璃和模糊效果只用于导航层，不降低表格和表单的文字对比度。
- 所有按钮、表单、对话框和菜单支持键盘焦点；图表必须同时提供数值摘要或表格替代。
- 密钥框保存后只显示掩码，例如 `sk-••••••••9A2F`，不提供“查看原文”功能。

## 6. 权限与后台会话

### 6.1 权限矩阵

| 操作 | 成员 | `admin` | `webmaster` |
| --- | ---: | ---: | ---: |
| 建立后台会话 | 否 | 是 | 是 |
| 查看用户、事件、用量 | 否 | 是 | 是 |
| 管理健康规则、食谱、应用更新 | 否 | 是 | 是 |
| 新建、编辑、测试、启停和归档渠道 | 否 | 是 | 是 |
| 录入或轮换 API Key | 否 | 是 | 是 |
| 授予或撤销 `admin` | 否 | 否 | 是 |
| 修改 `webmaster` | 否 | 否 | 否，继续由部署配置控制 |

### 6.2 会话设计

- `POST /api/admin/auth/login` 复用现有账号验证，但验证成功后必须再次检查 `admin` 或 `webmaster` 角色。
- 后台 Access Token 与 App Token 使用不同的 audience；Access Token 默认 15 分钟，只保存在 React 内存中。
- Refresh Token 默认最长 8 小时，保存到 HttpOnly、SameSite=Lax Cookie，路径限制为 `/api/admin/auth`。
- HTTPS 环境设置 `Secure`；仅本地开发允许显式关闭。生产内网 IP 访问也必须配置内部证书。
- 页面刷新后通过 `POST /api/admin/auth/refresh` 恢复短期 Access Token。
- 后台写接口除 JWT 外还必须校验 `Origin` 是否在后台允许列表中。
- 非管理员登录返回 `403`，不得先签发后台 Token 再由前端隐藏页面。

## 7. 数据模型

所有时间使用 `TIMESTAMPTZ` 保存 UTC，接口根据 `X-Timezone` 或查询参数转换展示时区。

### 7.1 `activity_events`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `BIGSERIAL` | 主键 |
| `user_id` | `UUID` | 用户，删除用户时级联删除 |
| `event_type` | `TEXT` | 登录、登出、启动、后台、记餐、删除餐次、AI 调用等 |
| `status` | `TEXT` | `success`、`failed`、`cancelled` |
| `source` | `TEXT` | `app`、`web`、`backend` |
| `metadata` | `JSONB` | 仅保存无敏感内容的枚举、端点和计数 |
| `ip_hash` | `TEXT` | 可选，不保存原始 IP |
| `created_at` | `TIMESTAMPTZ` | 事件时间 |

`metadata` 禁止包含提示词、图片、食谱内容、餐食详情、慢病、过敏原或其他健康资料。

### 7.2 `activity_daily_stats`

以 `stat_date + user_id + event_type` 为唯一键，保存成功数、失败数和最后发生时间。事件写入与日聚合在同一事务完成。

明细保留 90 天；每个 UTC 日首次事件写入时使用 PostgreSQL advisory lock 执行一次过期删除。每日聚合长期保留。

### 7.3 `ai_channels`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `BIGSERIAL` | 渠道 ID |
| `name` | `TEXT` | 管理员可读名称；仅在同一渠道类型内唯一 |
| `pool_kind` | `TEXT` | 渠道固定类型，仅允许 `text` 或 `vision`，创建后不可修改 |
| `provider_type` | `TEXT` | `zhipu`、`minimax`、`deepseek`、`openai`、`openai_compatible` |
| `base_url` | `TEXT` | 上游地址，按供应商预设校验 |
| `credential_ciphertext` | `BYTEA` | AES-256-GCM 密文 |
| `credential_nonce` | `BYTEA` | 每次加密随机 nonce |
| `credential_mask` | `TEXT` | 只用于后台展示 |
| `credential_fingerprint` | `TEXT` | HMAC 指纹，用于去重和审计 |
| `status` | `TEXT` | `disabled`、`enabled`、`cooldown`、`archived` |
| `last_tested_at` | `TIMESTAMPTZ` | 最近测试时间 |
| `last_test_status` | `TEXT` | 最近测试结果 |
| `cooldown_until` | `TIMESTAMPTZ` | 被动冷却截止时间 |
| `created_by` / `updated_by` | `UUID` | 管理员 |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | 审计时间 |

### 7.4 `ai_deployments`

一条记录表示一个渠道在一个逻辑模型池中的部署：

- `pool_kind`：仅允许 `text` 或 `vision`。
- `upstream_model`：供应商实际模型名。
- `priority`：整数，越大越优先。
- `weight`：同优先级健康渠道的分配权重，必须大于 0。
- `timeout_seconds`、`enabled`、`created_at`、`updated_at`。
- 唯一约束：`channel_id + pool_kind + upstream_model`。
- `ai_deployments.pool_kind` 必须与所属 `ai_channels.pool_kind` 一致，禁止跨池导入。

### 7.5 用量与余额口径

本地只累计供应商响应中实际返回的 Token 和调用次数，不允许人工填写或推算上游账户总额度。只有供应商提供官方余额/配额接口且同步成功时，才单独展示带来源和更新时间的上游余额；管理员配置的 `monthly_token_quota` 仅是 SNCP 本地路由熔断上限，不代表供应商资源包额度。

### 7.6 扩展 `ai_usage_logs`

保留现有字段，并增加：

- `channel_id`、`deployment_id`：允许为空，兼容历史数据。
- `request_id`：贯穿用户请求、回退尝试和审计。
- `source`：`sncp_user`、`admin_test`、`migration`。
- `status`、`http_status`、`error_code`、`latency_ms`。
- `attempt_no`：一次业务请求内的尝试序号。

只有供应商响应实际包含 `usage` 时才累计 Token；不得按文本长度估算后写入“实际用量”。

### 7.7 `admin_audit_logs`

保存管理员、动作、资源类型、资源 ID、结果、脱敏差异、来源 IP 哈希和时间。密钥写入只记录“已新增/已轮换”和指纹变化，不记录请求体或密文。

## 8. API 契约

所有列表接口统一返回：

```json
{
  "items": [],
  "pagination": {
    "page": 1,
    "page_size": 20,
    "total": 0,
    "has_more": false
  }
}
```

错误响应继续使用项目现有 `{ "error": "..." }` 结构；新增 `request_id` 响应头用于关联日志。

### 8.1 认证接口

| 方法与路径 | 行为 |
| --- | --- |
| `POST /api/admin/auth/login` | 验证账号、角色，设置刷新 Cookie，返回短期 Access Token 和 `AdminSession` |
| `GET /api/admin/auth/session` | 使用 Access Token 返回当前管理员与权限 |
| `POST /api/admin/auth/refresh` | 轮换后台刷新会话并返回新的 Access Token |
| `POST /api/admin/auth/logout` | 撤销后台刷新会话并清理 Cookie |

### 8.2 查询接口

- `GET /api/admin/overview?from=&to=&tz=`：用户、活跃、AI、Token、渠道健康和趋势。
- `GET /api/admin/users?q=&role=&active_from=&active_to=&page=&page_size=`：用户筛选和分页。
- `GET /api/admin/users/{id}`：账号、角色、健康档案、目标和聚合统计。
- `GET /api/admin/users/{id}/activities?type=&from=&to=&page=&page_size=`：单用户事件。
- `GET /api/admin/activity-events?user_id=&type=&status=&from=&to=&page=&page_size=`：全局事件。
- `GET /api/admin/audit-logs?actor_id=&action=&result=&from=&to=&page=&page_size=`：审计日志。

### 8.3 号池接口

| 方法与路径 | 行为 |
| --- | --- |
| `GET /api/admin/ai/channels` | 返回脱敏渠道列表及部署、额度和健康摘要 |
| `POST /api/admin/ai/channels` | 创建默认禁用渠道；请求可含密钥，响应不得回显 |
| `PATCH /api/admin/ai/channels/{id}` | 原子修改渠道名称、Base URL、可选的新 API Key 或启用状态；密钥留空时保持不变 |
| `PUT /api/admin/ai/channels/{id}/credential` | 录入或轮换凭据并撤销旧指纹 |
| `POST /api/admin/ai/channels/{id}/test` | 对文本/视觉部署执行最小测试，写入测试用量和审计 |
| `GET /api/admin/ai/pools/{text|vision}` | 获取池状态、部署和人工额度 |
| `PUT /api/admin/ai/pools/{text|vision}` | 批量保存启用、优先级、权重和额度 |
| `GET /api/admin/ai/usage` | 按时间、渠道、模型、类型、来源和状态统计用量 |

`AiChannelMasked` 只能包含掩码和指纹，不定义 `api_key`、`credential`、`ciphertext` 或 `nonce` 响应字段。

## 9. 模型路由与故障处理

### 9.1 路由状态机

```mermaid
stateDiagram-v2
    [*] --> LoadPool
    LoadPool --> NoChannel: 无可用部署
    LoadPool --> SelectPriority: 存在健康部署
    SelectPriority --> WeightedPick: 选择最高优先级
    WeightedPick --> Calling
    Calling --> Success: 2xx 且响应可解析
    Calling --> FailFast: 普通业务 4xx
    Calling --> Cooldown: 网络错误 / 超时 / 429 / 5xx
    Cooldown --> WeightedPick: 仍有未尝试部署
    Cooldown --> NoChannel: 已无未尝试部署
    Success --> [*]
    FailFast --> [*]
    NoChannel --> BusinessFallback
    BusinessFallback --> [*]
```

### 9.2 固定规则

- 只选择 `enabled`、未归档且未处于冷却期的渠道和部署。
- 先取最高优先级，再在同优先级部署中按权重随机选择。
- 同一次业务请求不重复尝试同一部署，最多尝试 3 个部署。
- 网络错误、超时、HTTP 408、429 和 5xx 允许回退；其他 4xx 直接返回业务错误，避免重复无效请求。
- 连续失败进入指数冷却，初始 30 秒，最长 10 分钟；成功调用重置失败计数。
- 管理员测试不参与普通用户的权重分配，但会更新渠道最近测试状态。
- 渠道配置变更增加版本号；后端工作进程在下次请求前原子重建 Router 快照，旧请求继续使用旧快照。

### 9.3 业务池映射

- `text`：营养分析、食谱推荐和其他纯文本生成。
- `vision`：食物识别、图片食谱草稿抽取。
- YOLO 不进入外部模型池；它继续作为本地视觉校验或降级。
- 文本池不可用时保留本地规则推荐和营养分析降级；视觉池不可用时根据现有 YOLO 配置返回本地识别或明确的降级结果。

## 10. 密钥与安全设计

### 10.1 加密和展示

- 使用 `cryptography` 提供的 AES-256-GCM，主密钥由 `AI_CREDENTIAL_MASTER_KEY` 以 Base64 形式注入。
- 每次新增或轮换使用新的 96 位随机 nonce；认证附加数据包含渠道 ID 和供应商类型，防止密文跨记录替换。
- 指纹使用独立 HMAC 密钥生成；加密主密钥、HMAC 密钥和密文不可存放在同一个数据库中。
- 主密钥缺失、长度错误或解密失败时，号池功能必须 fail closed，不得回退为明文保存。
- 日志过滤 `Authorization`、`api_key`、`credential`、Cookie、密文和请求体中的常见密钥字段。

### 10.2 网络与部署安全

- 生产环境无论使用域名还是内网 IP 都必须 HTTPS。
- 内网模式通过 VPN、私有 DNS、主机防火墙或反向代理白名单限制入口。
- 受限公网模式除管理员登录外，还必须部署 IP 白名单、VPN 或零信任访问层之一。
- Nginx 只暴露 Web 入口；PostgreSQL、Redis 和 Flask 容器端口不直接暴露到公网。
- CORS 不允许 `*`，只允许 App 正式来源、后台正式来源和显式本地开发来源。
- 登录、刷新、渠道测试和密钥变更配置独立限流。

## 11. 部署拓扑

```mermaid
flowchart TB
    U["内网或受限公网用户"] --> T["TLS / 访问控制"]
    T --> N["SNCP Admin Nginx"]
    N --> S["静态 Web"]
    N -->|"/api"| B["Flask Backend"]
    B --> DB[("PostgreSQL")]
    B --> RD[("Redis")]
    B --> UP["合法授权的模型供应商"]
```

建议在 `backend/docker-compose.yml` 增加 `admin-web` 服务，但不让它直接持有供应商密钥。正式域名证书由现有入口代理或独立 TLS 代理管理；内网证书使用组织内部 CA。

## 12. 实施、迁移与回滚

### 阶段 0：文档审阅

- 提交本文档和文档索引。
- 确认页面、权限、事件范围、供应商预设和部署方式。

### 阶段 1：独立后台骨架与只读数据（✅ 已实施）

- 创建 `SNCP-admin/`、同源 Nginx 配置和后台专用认证。
- 先迁移总览、用户列表和用户详情，只读验证现有统计口径。
- App 内后台继续保留（实际按需求提前进入阶段 4，App 内旧后台已下线）。

### 阶段 2：事件、审计与现有管理功能（✅ 已实施，事件/审计除外）

- 增加事件明细、每日聚合和审计表（未实施，属阶段 3 前置）。
- 接入登录、启动/后台、记餐、删除餐次和 AI 调用等关键事件（未实施）。
- 迁移健康规则、公共食谱和应用更新页面（✅ 已实施）。
- 现有 `/api/admin/dashboard`、`/api/admin/users/<id>` 等接口继续保留并被 Web 后台复用；新增 `GET /api/admin/overview` 与 `GET /api/admin/users`（分页契约）。

### 阶段 3：号池与 AI 调用切换（✅ 已实施）

- 增加渠道、部署、额度、AES-GCM 加密和 OpenAI 兼容路由。
- 提供一次性迁移脚本，把现有 `ZHIPU_API_KEY` 及文本/视觉模型导入两个部署；脚本必须支持 dry-run，并在缺少加密主密钥时拒绝执行。
- 使用 `AI_ROUTER_MODE=legacy|pool` 做一个发布周期的回滚开关。
- 在本地模拟供应商中完成回退、冷却和用量验证后，再让真实 SNCP AI 端点切到 `pool`。

### 阶段 4：旧后台下线（✅ 已实施，按需求提前执行）

- 已删除 App 设置页的管理入口和 `SNCP-app/app/admin/` 页面。
- 保留用户角色展示和后端管理 API（`SNCP-app` 更新弹窗中管理员「撤销本次更新」仍调用后端接口）。
- 号池稳定一个发布周期后，删除旧智谱直连代码、`legacy` 开关以及旧的 `ZHIPU_*` 密钥配置（随阶段 3 完成）。

### 回滚

- Web 回滚：停止 `admin-web` 服务，App 内旧后台在并行期继续可用。
- AI 回滚：将 `AI_ROUTER_MODE` 切回 `legacy`，不删除号池数据。
- 数据回滚：新表均为增量表；`ai_usage_logs` 新字段允许为空，不破坏历史记录。
- 密钥回滚：保留迁移前环境变量直到号池稳定；不得把解密后的数据库凭据导出到日志或文档。

## 13. 测试与验收

### 13.1 后端测试

- 使用 pytest、临时 PostgreSQL/Redis 和本地模拟 OpenAI 兼容服务。
- 覆盖文本、视觉、真实 `usage`、无 `usage`、400、408、429、500、超时和无法解析响应。
- 验证优先级只在最高级健康集合内选路，同级调用比例与权重相符，失败后不重复同一部署。
- 验证冷却、恢复、配置版本重载和并发请求不会泄漏或串用密钥。
- 验证普通成员无法建立后台会话，`admin` 不能修改角色，`webmaster` 可以修改 `admin`。
- 验证 90 天清理、长期聚合、时区边界以及事件 metadata 禁止字段。
- 验证数据库、API 响应和应用日志中没有 API Key 明文。

### 13.2 Web 测试

- ESLint 和 `tsc --noEmit`：静态检查。
- Vitest + Testing Library：登录守卫、权限条件、筛选参数、表单校验和密钥掩码。
- Playwright 本地端到端：登录、刷新会话、列表、详情、图表、渠道创建、测试、启停、轮换和归档。
- 使用桌面、平板宽度和暗色模式做截图检查；键盘完成登录、导航和渠道编辑。

### 13.3 验收条件

- 独立 URL 可完成现有后台全部操作，App 业务流程不依赖后台前端。
- 非管理员无法取得后台 Access Token，也无法调用后台 API。
- 用户资料、事件、日活/30 日活跃和趋势的统计口径与文档一致。
- 两个模拟供应商可分别组成文本池和视觉池，主渠道异常时按规则自动回退。
- Token 只按供应商实际 `usage` 累计，并能按渠道、模型、类型、来源和时间查询。
- 浏览器存储、数据库非密钥字段、API 响应、错误信息和日志都不存在密钥明文。
- 生产部署文档包含内网 IP、私有域名和受限公网域名三种入口示例。

## 14. 本地验证命令规划

实现阶段应提供以下本地命令，禁止以远程 CI 代替：

```powershell
# 后端
uv run pytest backend/tests

# 独立后台
cd SNCP-admin
npm run lint
npm run typecheck
npm run build

# 号池单元测试
cd ../backend
uv run pytest -q

# 现有 App 回归
cd ../SNCP-app
npm run lint
npm exec tsc --noEmit --pretty false
```

## 15. 采用的现有方案与用途

- [New API 渠道管理](https://docs.newapi.pro/zh/docs/guide/console/channel-management)：仅参考渠道、优先级、权重、连通性测试和用量看板的信息架构；不复制其 AGPL 代码和 UI。
- [OWASP Secrets Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)：约束最小权限、密钥生命周期、轮换、审计和禁止日志明文。
- [Vite Production Build](https://vite.dev/guide/build)：独立后台采用静态构建和 Nginx 托管。
- [智谱 OpenAI API 兼容文档](https://docs.bigmodel.cn/cn/guide/develop/openai/introduction)：智谱预设沿用 OpenAI 兼容请求格式，Token 以响应 `usage` 为准。
- [MiniMax OpenAI API 兼容文档](https://platform.minimax.io/docs/api-reference/text-openai-api)：MiniMax 预设使用其 `/v1` 兼容入口。
- [DeepSeek Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion)：DeepSeek 预设使用官方对话补全协议与 `usage`。
- [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)：OpenAI 与通用兼容渠道遵循统一消息结构。
- [Cryptography AESGCM](https://cryptography.io/en/stable/hazmat/primitives/aead/)：渠道密钥使用 32 字节主密钥、每次随机 12 字节 nonce 和绑定渠道身份的 AAD 加密。

## 16. 审阅重点

请重点确认以下事项；确认后实现阶段不再临时改变：

1. `admin` 与 `webmaster` 都可以管理上游密钥，但只有 `webmaster` 可以管理管理员角色。
2. 活跃事件只记录关键业务类型，不采集页面点击、提示词、图片或健康内容。
3. 事件明细保留 90 天，每日聚合长期保留。
4. 第一批供应商为智谱、MiniMax、DeepSeek、OpenAI 和通用 OpenAI 兼容渠道。
5. 调度采用优先级、同级权重、故障回退和冷却，不采用最低延迟动态路由。
6. Token 使用供应商真实 `usage`，额度由管理员人工配置。
7. New API 只作为交互参考，运行时能力直接使用各供应商官方 OpenAI 兼容协议。
8. 旧 App 后台已在功能对等后删除。
