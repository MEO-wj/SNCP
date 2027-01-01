#!/bin/sh
# 单容器同时启动 Gunicorn 后端与 Nginx 入口，避免 Swarm 内容器间网络/DNS 异常导致 502。
set -eu

cd /app/backend

.venv/bin/gunicorn \
  --chdir /app/backend \
  --bind 0.0.0.0:4420 \
  --workers 1 \
  --threads 8 \
  --timeout 120 \
  --access-logfile - \
  --error-logfile - \
  app:app &
GUNICORN_PID=$!

nginx -g 'daemon off;' &
NGINX_PID=$!

cleanup() {
  kill -TERM "$GUNICORN_PID" "$NGINX_PID" 2>/dev/null || true
}
trap cleanup TERM INT

# 任一进程退出则整个容器退出，交由 Swarm restart_policy 拉起。
while kill -0 "$GUNICORN_PID" 2>/dev/null && kill -0 "$NGINX_PID" 2>/dev/null; do
  sleep 2
done

cleanup
wait || true
exit 1
