# SNCP 管理后台镜像：node 多阶段构建 dist，nginx 托管并同源反代 /api 到 backend 服务。
#
# 构建上下文是仓库根（与 backend 镜像共用），compose 见 backend/docker-compose.yml 的 admin 服务。
# 国内网络拉取 npm 依赖较慢时，可设置 NPM_REGISTRY=https://registry.npmmirror.com（compose 插值或 --build-arg）。
#
# 运行后：
#   - 静态页面由 nginx 托管（/usr/share/nginx/html）
#   - /api 反代到 compose 网络内的 backend:4420，浏览器视角保持同源，
#     刷新会话 Cookie（Path=/api/admin/auth）与 Origin 守卫均按同源处理。
#   - 生产环境必须 HTTPS，并把 backend/.env 的 ADMIN_COOKIE_SECURE 置为 true。

# syntax=docker/dockerfile:1.7
ARG NPM_REGISTRY=https://registry.npmjs.org

FROM node:20-alpine AS build
ARG NPM_REGISTRY
WORKDIR /app
COPY SNCP-admin/package.json SNCP-admin/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci --no-audit --no-fund --registry=${NPM_REGISTRY}
COPY SNCP-admin/ ./
RUN npm run build

FROM nginx:stable-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY SNCP-admin/deploy/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
