# SNCP Docker 部署说明

本目录提供统一的 Docker 镜像构建、单机 Compose 验证与 Docker Swarm Stack 部署配置。

## 镜像与运行角色

`deploy/Dockerfile` 构建一个镜像，包含三部分：

- Flask 后端（Gunicorn 启动，监听 `4420`）
- Expo 网页版静态资源（由 Nginx 托管在 `/`）
- 管理后台静态资源（由 Nginx 托管在 `/admin/`，按 `VITE_BASE=/admin/` 构建）

Stack 中运行单个 `app` service，同一容器内同时启动：

- Gunicorn 后端（容器内 `4420`，对外端口 `10002`）
- Nginx 入口（容器内 `80`，对外端口 `10001`），托管网页版与 `/admin/` 管理后台，并把 `/api`、`/static` 代理到同容器 `127.0.0.1:4420`

由于后端与 Nginx 在同一容器内通过回环地址通信，不依赖 Swarm 内容器间 DNS/overlay 链路，避免跨节点网络异常导致 502。

## 数据库

数据库使用 Docker Swarm 中 PostgreSQL 机器的独立数据库：

- 主机：`100.64.215.125:5431`（Tailscale）
- 数据库：`sncp`
- 应用角色：`sncp_app`（仅拥有 `sncp` 库，非超级用户，无建库/建角色权限）
- 连接串保存在 `deploy/.env` 的 `DATABASE_URL`，该文件已被 `.gitignore` 忽略

`sncp` 库及角色已经创建并完成 `init_db()` 建表。后端启动时会继续执行幂等的 `init_db()`，不会触碰其它数据库。

## 端口

在 `.env` 中调整：

- `WEB_PORT`：统一入口（网页版、管理后台与 /api 代理）对外端口，默认 `10001`
- `API_PORT`：后端 API 直连端口，默认 `10002`（从 10001 向后递延）

如需新增其它对外 Service，按 `10003`、`10004` 继续向后分配。APP 重新打包时把 `EXPO_PUBLIC_API_BASE_URL` 设为 `http://<服务器地址>:<API_PORT>/api` 或统一走 `http://<服务器地址>:<WEB_PORT>/api`。

## 镜像自动构建（GHCR）

推送到 `main`（或推送 `v*.*.*` 标签、手动触发）时，`.github/workflows/docker-image.yml` 会自动执行：

```text
docker build -f deploy/Dockerfile -t ghcr.io/meo-wj/sncp:latest .
docker push ghcr.io/meo-wj/sncp:latest
```

同时会生成 `sha-<commit>` 标签；标签推送还会生成对应版本标签。构建使用官方 npm / PyPI 源与 `linux/amd64` 平台。

部署前请确认：

- 首次构建完成后，到 GitHub Packages 将该容器包设为 Public，或在部署机上执行 `docker login ghcr.io`（GitHub 用户名 + PAT，`read:packages` 权限）。
- 若使用 `docker stack deploy --with-registry-auth`，登录后会把凭据分发给 Swarm 工作节点。
- 若镜像仓库地址不同，修改 `deploy/.env` 中的 `SNCP_IMAGE` 即可。

## 本地 Compose 验证

确保已准备好 `deploy/.env`（可从 `.env.example` 复制并填写）：

```bash
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml ps
curl http://127.0.0.1:10001/api/health
curl http://127.0.0.1:10002/api/health
```

访问：

- 网页版：`http://<服务器地址>:10001/`
- 管理后台：`http://<服务器地址>:10001/admin/`
- API：`http://<服务器地址>:10002/api/health`

## Docker Swarm 部署

Swarm 集群节点需要能够通过 Tailscale 访问 `100.64.215.125:5431`，并且所有节点都能拉取同一个镜像。

1. 构建并推送镜像。`SNCP_IMAGE` 使用镜像仓库地址，例如：

```bash
docker build -f deploy/Dockerfile -t registry.example.com/sncp:2.0.0 .
docker push registry.example.com/sncp:2.0.0
```

单机管理器或所有节点已有本地镜像时，可以直接使用 `SNCP_IMAGE=sncp:latest`，部署时加 `--resolve-image never`。

2. 修改 `deploy/.env` 中的 `SNCP_IMAGE`、`API_PORT`、`WEB_PORT` 等参数。

3. 如果之前部署过旧的双 Service 版本，先清理旧 Stack（旧服务名会占用 10001/10002 端口），再部署：

```bash
cd deploy
docker stack rm sncp
set -a
. ./.env
set +a
docker stack deploy -c stack.yml --with-registry-auth sncp
```

4. 查看状态：

```bash
docker stack services sncp
docker service logs -f sncp_app
```

更新时修改 `.env` 或镜像标签后重新执行 `docker stack deploy`；回滚可使用 `docker service rollback sncp_app`。

## 持久化与升级

- `sncp_uploads`：食谱封面等上传文件，挂载到 `/app/backend/static/uploads`
- `sncp_releases`：APK/HBC 应用更新文件，挂载到 `/app/releases`

这两个卷为 Swarm 本地卷；运行 `sncp_app` 的节点挂载本地卷。若后续在多节点间迁移任务或需要多副本，请改为共享存储（NFS/CephFS 等）或给 `app` 添加节点放置约束。

## 安全提示

- `deploy/.env` 已加入 `.gitignore` 且权限为 600，请备份并不要提交或外发。
- 当前配置为 HTTP，`ADMIN_COOKIE_SECURE=false`。正式对外使用建议在 Swarm 前加 HTTPS 反向代理，并把 `ADMIN_COOKIE_SECURE=true`、`ADMIN_ALLOWED_ORIGINS` 更新为实际域名。
- `AUTH_JWT_SECRET`、`AUTH_REFRESH_HASH_KEY` 已在 `deploy/.env` 中重新生成。
- 如果使用镜像仓库，请按需配置 `docker login`；`docker stack deploy --with-registry-auth` 会把凭据下发给工作节点。
