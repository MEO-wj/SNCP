# syntax=docker/dockerfile:1.7
ARG PYTHON_IMAGE=python:3.11-slim
FROM ${PYTHON_IMAGE}
ARG APT_MIRROR=http://mirrors.tuna.tsinghua.edu.cn
ARG YOLO_EXTRAS="--extra yolo"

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
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 aapt apksigner default-jre-headless \
    && rm -rf /var/lib/apt/lists/*

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install uv -i https://pypi.tuna.tsinghua.edu.cn/simple

COPY backend/pyproject.toml backend/uv.lock ./
# 依赖层使用 BuildKit 缓存挂载：即使本层重建也复用已下载的 wheel，不必重下 torch 等大包。
RUN --mount=type=cache,id=sncp-uv-cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev ${YOLO_EXTRAS} --default-index https://pypi.tuna.tsinghua.edu.cn/simple
# 锁定 CPU 版 torchvision，避免与 PyPI 版本 ABI 不匹配导致 torchvision::nms 缺失
RUN --mount=type=cache,id=sncp-uv-cache,target=/root/.cache/uv \
    if [ -n "${YOLO_EXTRAS}" ]; then uv pip install --python .venv/bin/python --index-url https://download.pytorch.org/whl/cpu --no-deps --reinstall "torchvision==0.27.0+cpu"; fi

COPY backend /app/backend
COPY ai_end /app/ai_end

EXPOSE 4420

CMD [".venv/bin/flask", "--app", "app", "run", "--host", "0.0.0.0", "--port", "4420"]
