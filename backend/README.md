# Backend

`backend` 是项目的 Flask API 服务，负责认证、餐次、健康档案、食谱、提醒、后台管理和 AI 接口编排。

## 目录作用

```text
backend/
├── app.py         # Flask 入口
├── config.py      # 配置加载
├── db.py          # 数据库连接与初始化建表
├── routes/        # API 路由
├── repository/    # SQL 访问层
├── services/      # 认证、推荐、营养计算等领域逻辑
├── models/        # 轻量数据模型
├── data/          # 内置默认数据
├── scripts/       # 辅助脚本
├── Dockerfile
└── docker-compose.yml
```

## 技术栈

- Python 3.11
- Flask 3.1
- psycopg 3
- PostgreSQL
- bcrypt + PyJWT
- Pillow

## 主要接口模块

- `routes/auth.py`：登录、注册、刷新令牌、当前用户、密码修改
- `routes/profile.py`：健康档案
- `routes/meals.py`：餐次创建、查询、删除
- `routes/recipes.py`：公共/服务器食谱库
- `routes/reminders.py`：提醒
- `routes/admin.py`：后台管理
- `routes/ai.py`：AI 能力入口
- `routes/update.py`：客户端版本检测、安卓 APK 下载

## 本地启动

### 方式 A：只用 Docker 跑依赖

先准备环境变量：

```bash
copy .env.example .env
```

如果你打算在宿主机直接运行 Flask，请把 `.env` 里的以下配置改成本机地址：

```env
DATABASE_URL=postgresql://sncp:change-me-db-password@localhost:5432/sncp
```

启动 PostgreSQL

```bash
docker compose up -d db
```

安装依赖并启动服务：

```bash
uv sync
uv run python app.py
```

### 方式 B：后端全走 Docker

```bash
copy .env.example .env
docker compose up --build
```

## 环境变量重点

### 必填

- `DATABASE_URL`
- `AUTH_JWT_SECRET`
- `AUTH_REFRESH_HASH_KEY`

### 常用

- `RATELIMIT_STORAGE_URI` 仅供限流使用，默认 `memory://`
- `ADMIN_PHONE`
- `ADMIN_PASSWORD`
- `ADMIN_PHONES`

### AI 相关

- `ZHIPU_API_KEY`
- `AI_CHANNEL_MASTER_KEY`：32 字节 Base64 主密钥，只用于服务端加解密号池凭据
- `AI_ROUTER_MODE`：`legacy` 保留智谱直连，`pool` 启用数据库多供应商路由
- `AI_FOOD_RECOGNITION_URL`
- `AI_NUTRITION_ANALYSIS_URL`
- `YOLO_FOOD_CONF` 为首识后触发复核的阈值，初始值 0.55，仍需本地标注集校准。
- 管理员在公共食谱页可以输入采集指令，也可按发布日期采集。所有候选需人工审批。原服务器开关 `COOK1COOK_SYNC_ENABLED` 已移除。后台“自动补库”只控制定时更新和推荐不足时的同步，新库默认关闭。

本机使用 `uv sync --extra yolo`。Docker 默认安装该依赖组。首识需提供 `ai_end/models/full_uec69.pt`，权重未随仓库分发。缺失时自动走一次视觉复核。

### 更新发布

- `APP_UPDATE_LATEST_VERSION`
- `APP_UPDATE_LATEST_BUILD`
- `APP_UPDATE_MIN_SUPPORTED_BUILD`
- `APP_UPDATE_FORCE_UPDATE`
- `APP_UPDATE_RELEASE_NOTES`
- `APP_UPDATE_ANDROID_RELEASE_DIR`
- `APP_UPDATE_ANDROID_DOWNLOAD_NAME`
- `APP_UPDATE_ANDROID_APK_PATH`
- `APP_UPDATE_ANDROID_APK_URL`

## APK 更新接口

- `GET /api/update/check?platform=android&build=41&version=1.3.0`
  返回是否需要更新、是否强制更新、最新构建号和 APK 下载链接。
- `GET /api/update/android/apk`
  当固定目录下存在 `APP_UPDATE_ANDROID_DOWNLOAD_NAME` 对应的 APK 时由当前后端直接下发 APK；
  其次可回退到 `APP_UPDATE_ANDROID_APK_PATH`；
  当只配置了 `APP_UPDATE_ANDROID_APK_URL` 时会 302 跳转到外部下载地址。

## 通过后台发布 Android 更新

1. 在管理后台「应用更新」拖入一个 APK 或 Hermes 字节码文件（`.hbc`）。上传沿用管理员身份和来源校验，单文件最大 512 MiB。仅上传接口的反向代理请求上限需设为 513 MiB，保留表单开销。
2. `POST /api/admin/app-update/upload` 接收表单字段 `file`，保存到 `APP_UPDATE_ANDROID_RELEASE_DIR/uploads/<sha256>/<文件名>`。容器中默认为 `/app/releases`，对应宿主机 `../releases`，需可写并支持硬链接。上传与发布独立，移除待发布文件只清空表单。请按需清理未引用文件，保留所有签名清单引用的资源。
3. APK 建议优先从 GitHub 构建环境直接用 Gradle 生成正式签名包，沿用原证书和递增的 versionCode。Docker 镜像通过 [Android apksigner](https://developer.android.com/tools/apksigner) 验签并用 aapt 读取包名和版本。验签不核对历史证书，请确保来源可信。非容器环境请安装相同工具，否则仅校验 ZIP 结构并从 `SNCP-1.5.0-110.apk` 一类文件名预填，需人工核对。发布后 APK 配置即时写入数据库。旧环境变量配置仍可读取，后台不再接受任意服务器路径。
4. HBC 填写与 APK 一致的 `runtimeVersion`。单文件只支持不需要额外资源的业务代码。独立的 `PUT / DELETE /api/admin/app-update/hbc` 发布或撤销当前 HBC，记录存于发布目录的 `current-hbc.json`，仅保留一个当前运行时，不改变 APK 升级策略。
5. 下载地址为 `/api/update/files/<sha256>/<文件名>`，只有当前发布的文件可从此地址获取。撤销停止新分发，不会卸载或回退已运行的代码。

### 可选的 OTA 签名清单

未配置签名时 HBC 仅供文件下载。启用前在后端进程环境中设置 `OTA_PUBLIC_ORIGIN`（手机可访问的 HTTPS 站点根地址）和 `OTA_SIGNING_KEY`（容器内只读挂载的 RSA PEM 私钥文件路径，至少 2048 位，放在发布目录之外）。Compose 可通过 env_file 注入变量，私钥需另外挂载。两项同时生效后重新发布 HBC。

按 [Expo Updates v1](https://docs.expo.dev/technical-specs/expo-updates-1/) 的 JSON 清单格式，`GET /api/update/ota/manifest` 仅向运行时匹配的 Android 请求提供签名清单，其他请求返回 204。签名资源地址 `/api/update/ota/assets/…` 保持可用。客户端需另行集成 expo-updates、配置同一运行时、清单地址和对应的签名证书（main，rsa-v1_5-sha256），再构建首个支持 OTA 的 APK。上线前用正式签名测试包验证加载和故障恢复。

上传接口参考 [Flask 文件上传](https://flask.palletsprojects.com/en/stable/patterns/fileuploads/)，进度事件参考 [MDN XMLHttpRequest.upload](https://developer.mozilla.org/en-US/docs/Web/API/XMLHttpRequest/upload)。

## 数据层说明

- 数据库结构由 `db.py` 中的 `init_db()` 在启动时幂等创建
- 当前没有独立 migration 工具
- 排序版本、食谱 ID 列表、用户行为与采集进度保存在 PostgreSQL。向量使用同一模型空间的本地 SQLite 索引。

<a id="cook1cook"></a>
## Cook1Cook 采集与旧食谱修复

### 检索与用户预览

配置 `AI_ROUTER_MODE=pool` 并启用文本部署。模型解析意图、翻译和生成简介可能产生调用费用。没有可用的意图模型时，应用仍会做本地文字与语义检索。新采集内容需通过文本模型的简介检查。

- 默认推荐把合格候选按匹配度排序后分成前 25%、中间 50%、后 25% 三区间，每批 6 张从三区间分别随机选 2、3、1 张，每轮排序生成 3 批共 18 张。`total` 为合格候选总数，`next_offset` 在生成序列内推进，第 4 次换批触发重排。刷新 3 批后、累计点击 3 道不同食谱或收藏变化时重新执行向量匹配排序，收藏变化立即重排。关键词、标签和明确搜索仍走确定性排序分页。
- `POST /api/ai/recommend` 接收 `keyword`。明确菜名按名称、别名、食材匹配。模糊需求提炼为语义检索词，其中已知的饮食偏好加入兴趣画像，不改健康档案。30 分钟内同词去重，一次兴趣使用 24 小时，累计 3 次后使用至最近一次的 30 天后。翻页和从详情返回不重复记录。
- 库内匹配不足时按意图提交任务，返回 `refill.job_id`。客户端通过 `GET /api/recipes/refill/<job_id>` 读取进度和最多 6 道带图预览。只允许任务所有者在任务开始后 30 分钟内读取。预览按最新饮食限制过滤，`review_id` 仅标识待审核记录，`id=0` 不可用于收藏。通过或驳回后，后续请求不再返回该候选。
- [Cook1Cook 分类目录](https://cook1cook.com/zh-hk/category)提供分类编号，公开分类页的“载入更多”请求提供分页候选。[饮食目标专题](https://cook1cook.com/zh-hk/goal/quick-meals)用于快手菜等需求。[公开目录](https://cook1cook.com/sitemap.xml)用于无条件补库和日期任务。站内关键词搜索需要会员登录，程序仅访问公开页面，精确菜名在候选标题中核对。在线任务限制翻页和详情数，无法保证搜遍全站。

### 采集与审批

管理接口均位于 `/api/admin/recipe_sources/cook1cook`，需要后台管理员会话。向 `POST /agent` 提交 `message`，使用 `GET /jobs/latest` 恢复任务，向 `POST /jobs/<id>` 发送 `action` 为 `pause`、`resume` 或 `stop`。明确新增数量按去重后送审数计，“100 多”按 120 处理。补足总量时扣除正式库和待审核新增候选，驳回后可再次提交差额任务。

使用 `GET /reviews` 分页读取候选，`limit=0` 只读取数量。`PATCH /reviews/<id>` 保存编辑，`POST /reviews` 接受 `ids` 数组和 `approve` 或 `reject` 动作。后台任务与用户搜索独立排队，所有采集路径都进入同一审核区。启用新版前停止旧采集进程，由启动时的 `init_db()` 增量建表，已有正式食谱保持不变。回滚前先停止任务，保留数据库与上传卷备份，避免旧版采集进程跳过审批。

### 内容处理和旧数据修复

使用后端锁文件安装依赖，在文本号池中启用可用模型。采集使用 [OpenCC 的 hk2s 转换](https://github.com/yichen0831/opencc-python) 处理香港繁体，原始资料只保存在采集目录用于复核。原文需要翻译时先翻译，所有新发布的采集食谱均调用文本模型生成简体简介。缺少可靠营养依据时只写原料和做法。简介进入向量模板 v3，旧索引不混用。未配置在线 Embedding 时仍沿用本地向量策略。

封面限定 Cook1Cook 及其图片域名的 HTTPS 请求，不跟随重定向。用项目已有的 [Pillow](https://pillow.readthedocs.io/en/stable/reference/Image.html) 解码并压缩为最长边 1200 像素、最大 512 KiB 的 JPEG。后台和 App 使用同一条站内路径。部署时保持 `/static/` 代理及 Compose 的 `sncp_recipe_uploads` 持久卷，备份时包含上传目录。

旧版食谱可从后台按原发布日期回拉。也可以在后端容器工作目录执行以下命令，每批最多处理 100 道，使用采集目录中的原文和模型号池，可能产生调用费用。

```bash
.venv/bin/flask --app app repair-cook1cook --limit 100
```

命令只生成修复候选，已修复、待审核、已驳回和人工编辑的记录会跳过。`collected` 表示已送审，`pending` 和 `errors` 显示处理失败情况。压缩图片在审核期间由服务器暂存。管理员批准时按最终简体内容生成向量，校验成功后才发布站内封面和食谱。向量失败会保留待审核记录，可以重试。

旧外链不会下发，尚无站内封面的旧采集食谱暂停参与推荐。人工维护的这类记录需要在后台上传封面。回滚前保留原有食谱库、采集目录和上传卷备份。

## 常用脚本

创建或更新管理员账号：

```bash
uv run python scripts/create_admin_user.py
```

将现有智谱配置迁移到 AI 号池（先检查，再执行）：

```bash
uv run python scripts/migrate_zhipu_to_ai_pool.py
uv run python scripts/migrate_zhipu_to_ai_pool.py --apply
```

后台的“AI 号池”页面支持智谱 GLM、MiniMax、DeepSeek、OpenAI 与任意 OpenAI 兼容渠道。渠道不再区分号池类型，模型部署通过 `capabilities`（`text`、`vision`、`embedding`）声明能力，同一部署可同时服务文本与视觉路由；部署通过 `PUT /api/admin/ai/channels/<channel_id>/deployments` 按渠道整体保存，`POST /api/admin/ai/channels/test-all` 可用可选的 `capability` 过滤测试范围。先录入渠道和模型并完成测试，再把 `AI_ROUTER_MODE` 切为 `pool`；需要回滚时改回 `legacy`，数据库号池配置不会丢失。

## 新人最该先看哪些文件

1. `app.py`
2. `config.py`
3. `db.py`
4. `routes/auth.py`
5. `routes/meals.py`
6. `services/auth_service.py`
7. `services/cache_service.py`

## 开发注意点

- 路由层负责鉴权和响应，SQL 尽量放在 `repository/`
- 所有按天统计都受请求时区头影响
- 餐次、档案、目标、食谱修改后会触发缓存版本号变化
- 公共食谱与私有食谱共用一张表，用 `user_id is null` 区分

## 相关文档

