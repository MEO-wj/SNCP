# syntax=docker/dockerfile:1.7
# SNCP 统一镜像：构建 Expo 网页版、管理后台静态资源与 Flask 后端运行时。
# 同一镜像可由 Swarm 分别以 backend（Gunicorn）和 web（Nginx）两个 service 角色运行。

ARG NODE_IMAGE=node:22-alpine
ARG PYTHON_IMAGE=python:3.11-slim
ARG NPM_REGISTRY=https://registry.npmmirror.com
ARG APT_MIRROR=http://mirrors.tuna.tsinghua.edu.cn
ARG PYPI_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple

# 1) Expo 网页版静态构建；生产同源请求固定走 /api。
FROM ${NODE_IMAGE} AS web-build
ARG NPM_REGISTRY
WORKDIR /app/SNCP-app
COPY SNCP-app/package.json SNCP-app/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci --no-audit --no-fund --registry=${NPM_REGISTRY}
COPY SNCP-app/ ./
ENV EXPO_NO_TELEMETRY=1 \
    CI=1 \
    EXPO_PUBLIC_API_BASE_URL=/api
RUN npx --no-install expo export -p web

# 2) 管理后台静态构建，挂载在 /admin/ 子路径。
FROM ${NODE_IMAGE} AS admin-build
ARG NPM_REGISTRY
WORKDIR /app/SNCP-admin
COPY SNCP-admin/package.json SNCP-admin/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci --no-audit --no-fund --registry=${NPM_REGISTRY}
COPY SNCP-admin/ ./
ENV VITE_BASE=/admin/
RUN npm run build

# 3) 后端运行时 + Nginx，一份镜像承载 backend 与 web 两种启动命令。
FROM ${PYTHON_IMAGE}
ARG APT_MIRROR
ARG YOLO_EXTRAS="--extra yolo"
ARG PYPI_INDEX

WORKDIR /app/backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    UV_LINK_MODE=copy

RUN set -eux; \
    if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
        sed -i "s|http://deb.debian.org|${APT_MIRROR}|g; s|http://security.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources; \
    elif [ -f /etc/apt/sources.list ]; then \
        sed -i "s|http://deb.debian.org|${APT_MIRROR}|g; s|http://security.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list; \
    fi; \
    apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 aapt apksigner default-jre-headless nginx \
    && rm -rf /var/lib/apt/lists/*

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install uv -i ${PYPI_INDEX}

COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,id=sncp-uv-cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev ${YOLO_EXTRAS} --default-index ${PYPI_INDEX}
RUN --mount=type=cache,id=sncp-uv-cache,target=/root/.cache/uv \
    if [ -n "${YOLO_EXTRAS}" ]; then \
        uv pip install --python .venv/bin/python --index-url https://download.pytorch.org/whl/cpu --no-deps --reinstall "torchvision==0.27.0+cpu"; \
    fi

# Gunicorn 作为生产 WSGI 容器入口，单进程多线程以保留应用内的采集调度线程。
RUN --mount=type=cache,id=sncp-uv-cache,target=/root/.cache/uv \
    uv pip install --python .venv/bin/python --index-url ${PYPI_INDEX} "gunicorn==23.0.0"

COPY backend /app/backend
COPY ai_end /app/ai_end

# 清理 Debian 默认站点，仅保留 deploy/nginx.conf。
RUN rm -f /etc/nginx/sites-enabled/default
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=web-build /app/SNCP-app/dist /usr/share/nginx/html
COPY --from=admin-build /app/SNCP-admin/dist /usr/share/nginx/html/admin

EXPOSE 4420 80

# 默认角色：Flask 后端。
CMD [".venv/bin/gunicorn", "--chdir", "/app/backend", "--bind", "0.0.0.0:4420", "--workers", "1", "--threads", "8", "--timeout", "120", "--access-logfile", "-", "--error-logfile", "-", "app:app"]
