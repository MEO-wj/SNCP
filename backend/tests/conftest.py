"""测试启动前的环境兜底：认证服务在导入期校验密钥，CI 无 .env 时必须提供测试值。"""

import os

# 仅作导入期校验使用，不连接真实数据库也不签发真实令牌。
os.environ.setdefault("AUTH_JWT_SECRET", "test-only-nonpersistent-jwt-secret")
os.environ.setdefault("AUTH_REFRESH_HASH_KEY", "test-only-nonpersistent-refresh-key")
