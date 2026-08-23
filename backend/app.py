"""Flask应用主入口文件。

该文件初始化Flask应用，配置CORS、日志、Redis连接等基础设置，并注册路由。
"""

from __future__ import annotations

import logging
from pathlib import Path
import sys
import time
from typing import Any

from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import redis

# 确保脚本运行时能找到 backend 包
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import Config
from backend.db import init_db

# 初始化配置
config = Config()

# 设置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def _initialize_database() -> None:
    last_error: Exception | None = None
    for attempt in range(1, config.db_init_max_attempts + 1):
        try:
            init_db()
            logger.info("database initialization completed")
            return
        except Exception as exc:
            last_error = exc
            if attempt >= config.db_init_max_attempts:
                break
            logger.warning(
                "database initialization attempt %s/%s failed: %s; retrying in %ss",
                attempt,
                config.db_init_max_attempts,
                exc,
                config.db_init_retry_delay_seconds,
            )
            time.sleep(config.db_init_retry_delay_seconds)

    raise RuntimeError("database initialization failed after retries") from last_error

# 初始化Flask应用
app = Flask(__name__)

# 配置应用
# 1. JWT签名密钥
app.config['SECRET_KEY'] = config.auth_jwt_secret or 'dev-secret'  # 用于JWT签名
# 2. JSON响应支持中文
app.config['JSON_AS_ASCII'] = False  # 支持中文

# 配置CORS
# 支持跨域资源共享，允许前端应用从不同域名访问API
CORS(app, origins=config.cors_allow_origins or ['*'])  # 允许所有来源，生产环境应限制具体域名

# 后台认证使用 HttpOnly Cookie，必须显式允许来源并携带凭据
from backend.routes.admin_auth import bp as admin_auth_bp
from flask_cors import CORS as _CORS
_CORS(
    admin_auth_bp,
    origins=config.admin_allowed_origins or ["http://localhost:5173", "http://127.0.0.1:5173"],
    supports_credentials=True,
    allow_headers=["Content-Type", "Authorization"],
)

# 初始化数据库结构与索引（幂等）
_initialize_database()

# 初始化Redis连接
# 用于缓存API响应，提升性能并减少数据库压力
redis_client = None
try:
    redis_client = redis.Redis(
        host=config.redis_host,  # Redis服务器地址
        port=config.redis_port,  # Redis端口
        db=config.redis_db,      # Redis数据库
        password=config.redis_password  # Redis密码
    )
    # 测试连接
    redis_client.ping()
    logger.info("成功连接到Redis服务器")
except Exception as e:
    logger.error(f"无法连接到Redis服务器: {e}")
    redis_client = None
    # 注意：Redis连接失败不影响API基本功能，只是缓存功能不可用

app.extensions["redis_client"] = redis_client

# 配置API限流
# 使用真实客户端IP作为唯一标识，避免反向代理导致同IP限流
def _get_client_ip() -> str:
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        ip = forwarded_for.split(",")[0].strip()
        if ip:
            return ip
    real_ip = request.headers.get("X-Real-IP", "").strip()
    if real_ip:
        return real_ip
    return get_remote_address()

rate_limits: list[str] = []
if config.rate_limit_per_day:
    rate_limits.append(f"{config.rate_limit_per_day} per day")
if config.rate_limit_per_hour:
    rate_limits.append(f"{config.rate_limit_per_hour} per hour")

def _build_redis_storage_uri() -> str:
    if config.redis_password:
        return f"redis://:{config.redis_password}@{config.redis_host}:{config.redis_port}/{config.redis_db}"
    return f"redis://{config.redis_host}:{config.redis_port}/{config.redis_db}"

storage_uri = _build_redis_storage_uri() if redis_client else "memory://"

limiter = Limiter(
    _get_client_ip,
    app=app,
    default_limits=rate_limits,
    storage_uri=storage_uri,
    enabled=bool(rate_limits),
)

# 全局错误处理
@app.errorhandler(400)
def bad_request(error: Any) -> tuple[Any, int]:
    """处理400错误"""
    return jsonify({"error": "请求参数错误"}), 400

@app.errorhandler(401)
def unauthorized(error: Any) -> tuple[Any, int]:
    """处理401错误"""
    return jsonify({"error": "未授权访问"}), 401

@app.errorhandler(403)
def forbidden(error: Any) -> tuple[Any, int]:
    """处理403错误"""
    return jsonify({"error": "禁止访问"}), 403

@app.errorhandler(404)
def not_found(error: Any) -> tuple[Any, int]:
    """处理404错误"""
    return jsonify({"error": "资源不存在"}), 404

@app.errorhandler(500)
def internal_server_error(error: Any) -> tuple[Any, int]:
    """处理500错误"""
    logger.error(f"服务器内部错误: {error}")
    return jsonify({"error": "服务器内部错误"}), 500

# 健康检查端点
@app.route('/api/health', methods=['GET'])
def health_check() -> tuple[Any, int]:
    """健康检查端点"""
    return jsonify({
        "status": "ok",
        "service": "nutrition-api",
        "version": "0.1.0",
        "build": "yolo-glm-food-recognition",
        "features": {
            "yolo_food": {
                "enabled": config.yolo_food_enabled,
                "weight_exists": config.yolo_food_weight_path.exists(),
                "labels_exists": config.yolo_food_labels_path.exists(),
                "aliases_exists": config.yolo_food_aliases_path.exists(),
                "confidence": config.yolo_food_conf,
                "require_reference": config.yolo_food_require_reference,
            }
        },
    }), 200

# 导入并注册路由
from backend.routes import auth, ai, dashboard, meals, profile, recipes, reminders, admin, update

app.register_blueprint(auth.bp, url_prefix="/api/auth")
app.register_blueprint(ai.bp, url_prefix="/api/ai")
app.register_blueprint(dashboard.bp, url_prefix="/api/dashboard")
app.register_blueprint(meals.bp, url_prefix="/api/meals")
app.register_blueprint(profile.bp, url_prefix="/api/profile")
app.register_blueprint(recipes.bp, url_prefix="/api/recipes")
app.register_blueprint(reminders.bp, url_prefix="/api/reminders")
app.register_blueprint(admin.bp, url_prefix="/api/admin")
app.register_blueprint(admin_auth_bp, url_prefix="/api/admin/auth")
app.register_blueprint(update.bp, url_prefix="/api/update")

if __name__ == '__main__':
    # 开发环境运行
    app.run(host='0.0.0.0', port=4420, debug=True)
