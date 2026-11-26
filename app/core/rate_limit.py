"""接口限流（05 §5）：Redis ZSET 滑窗 + 四阈值依赖，Redis 挂时按接口降级。

- login/IP/次每分钟 → DB 兜底查 login_failures 近一窗（DB 也挂 → 放行 + 告警）
- order/IP/次每分钟 → DB 兜底查 orders.client_ip 近一窗（DB 也挂 → 放行 + 告警）
- write/IP/次每分钟 → 放行 + 告警（无 DB 计数）
- download/用户/次每分钟 → 503 QUOTA_UNAVAILABLE，不放行
"""
import logging
import math
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_db, get_redis
from app.core.exceptions import BizError
from app.core.iputil import sanitize_ip
from app.db.models import LoginFailure, Order, User

logger = logging.getLogger("app.rate_limit")

# ZSET 滑窗原子脚本：返回 [1, oldest_ms]（命中）或 [0]（放行）
_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGEBYSCORE', key, 0, 0, 'LIMIT', 0, 1)
  return {1, oldest[1] or now}
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return {0}
"""


def _rate_limited(retry: int) -> BizError:
    return BizError(
        f"操作过于频繁，请 {retry} 秒后再试",
        status=429,
        code="RATE_LIMITED",
        headers={"Retry-After": str(retry)},
    )


def _sliding_hit(scope: str, dim: str, subject: str, limit: int) -> int | None:
    """Redis 滑窗：命中返回重试秒数，放行返回 None；Redis 不可用抛 RedisError 由调用方降级。

    key 内嵌 window/limit：测试 monkeypatch settings 后 key 天然隔离。
    """
    window_s = settings.rl_window_seconds
    key = f"rl:{scope}:{dim}:{subject}:{window_s}:{limit}"
    now_ms = int(time.time() * 1000)
    window_ms = window_s * 1000
    member = f"{now_ms}:{secrets.token_hex(4)}"
    r = get_redis()
    r.ping()
    out = r.eval(_LUA, 1, key, now_ms, window_ms, limit, member)
    if out and int(out[0]) == 1:
        oldest_ms = int(out[1])
        return max(1, math.ceil((oldest_ms + window_ms - now_ms) / 1000))
    return None


def _fallback_login_count(db: Session, ip: str | None) -> int:
    """Redis 挂：登录失败近一窗计数（ip 桶 + unknown 桶合并）。"""
    now = datetime.now(timezone.utc)
    cond = LoginFailure.created_at >= now - timedelta(seconds=settings.rl_window_seconds)
    if ip is None:
        cond = cond & LoginFailure.ip.is_(None)
    else:
        cond = cond & or_(LoginFailure.ip == ip, LoginFailure.ip.is_(None))
    return db.scalar(select(func.count()).select_from(LoginFailure).where(cond)) or 0


def _fallback_order_count(db: Session, ip: str | None) -> int:
    """Redis 挂：下单近一窗计数（client_ip 桶 + unknown 桶合并）。"""
    now = datetime.now(timezone.utc)
    cond = Order.created_at >= now - timedelta(seconds=settings.rl_window_seconds)
    if ip is None:
        cond = cond & Order.client_ip.is_(None)
    else:
        cond = cond & or_(Order.client_ip == ip, Order.client_ip.is_(None))
    return db.scalar(select(func.count()).select_from(Order).where(cond)) or 0


def rl_login_ip(request: Request, db: Session = Depends(get_db)) -> None:
    """登录 IP 限流（05 §5）。Redis 挂 → DB 兜底；DB 也挂 → 放行 + 告警。"""
    limit = settings.rl_login_ip_per_min
    ip = sanitize_ip(request.client.host if request.client else None)
    try:
        retry = _sliding_hit("login", "ip", ip or "unknown", limit)
    except RedisError:
        try:
            if _fallback_login_count(db, ip) >= limit:
                raise _rate_limited(settings.rl_window_seconds)
        except SQLAlchemyError:
            logger.warning("限流降级：DB 不可用，放行登录 IP 限流 (ip=%s)", ip)
        return
    if retry is not None:
        raise _rate_limited(retry)


def rl_order_ip(request: Request, db: Session = Depends(get_db)) -> None:
    """下单 IP 限流（05 §5）。Redis 挂 → DB 兜底；DB 也挂 → 放行 + 告警。"""
    limit = settings.rl_order_ip_per_min
    ip = sanitize_ip(request.client.host if request.client else None)
    try:
        retry = _sliding_hit("order", "ip", ip or "unknown", limit)
    except RedisError:
        try:
            if _fallback_order_count(db, ip) >= limit:
                raise _rate_limited(settings.rl_window_seconds)
        except SQLAlchemyError:
            logger.warning("限流降级：DB 不可用，放行下单 IP 限流 (ip=%s)", ip)
        return
    if retry is not None:
        raise _rate_limited(retry)


def rl_write_ip(request: Request) -> None:
    """其余写接口 IP 限流（05 §5）。Redis 挂 → 放行 + 告警（无 DB 计数）。"""
    limit = settings.rl_write_ip_per_min
    ip = sanitize_ip(request.client.host if request.client else None)
    try:
        retry = _sliding_hit("write", "ip", ip or "unknown", limit)
    except RedisError:
        logger.warning("限流降级：Redis 不可用，放行写接口 IP 限流 (ip=%s)", ip)
        return
    if retry is not None:
        raise _rate_limited(retry)


def rl_download_user(request: Request, current: User = Depends(get_current_user)) -> None:
    """下载用户维度限流（05 §5：用户 id 计数）。Redis 挂 → 503 QUOTA_UNAVAILABLE，不放行。"""
    limit = settings.rl_download_user_per_min
    try:
        retry = _sliding_hit("download", "user", str(current.id), limit)
    except RedisError:
        raise BizError("下载服务暂不可用（配额服务故障），请稍后重试", status=503, code="QUOTA_UNAVAILABLE")
    if retry is not None:
        raise _rate_limited(retry)
