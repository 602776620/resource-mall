"""首页列表缓存（05 §6）：查询条件维度 key，TTL 120s，商品增删改/上下架主动 DEL，
Redis 故障时静默降级直查 DB。

MVP 单实例：失效走 scan + 批量 DEL（数据量小可接受）；所有 Redis 调用吞异常，
缓存故障绝不阻塞首页。
"""
import hashlib
import json
import logging

logger = logging.getLogger("app")

KEY_PREFIX = "cache:home:"
TTL_SECONDS = 120  # 05 §6：首页列表缓存 TTL


def _get_redis():
    """惰性导入，便于测试 monkeypatch 降级路径。"""
    from app.core.deps import get_redis

    return get_redis()


def build_key(
    *,
    category: str | None,
    keyword: str | None,
    sort: str,
    price_min_cents: int | None,
    price_max_cents: int | None,
    page: int,
    page_size: int,
) -> str:
    """规范化查询参数 → sha1[:16]。keyword 为自由文本，必须参与 key（不能用单 key 方案）。"""
    canonical = {
        "category": category,
        "keyword": keyword,
        "sort": sort,
        "price_min_cents": price_min_cents,
        "price_max_cents": price_max_cents,
        "page": page,
        "page_size": page_size,
    }
    raw = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
    return KEY_PREFIX + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def get(key: str) -> tuple[list[dict], int] | None:
    """命中 → (items, total)；未命中或 Redis 异常 → None（调用方降级直查 DB）。"""
    try:
        raw = _get_redis().get(key)
    except Exception as e:  # noqa: BLE001 - 降级铁律：缓存故障不上抛
        logger.warning("home-cache: get failed, degrade to db: %s", e)
        return None
    if raw is None:
        return None
    try:
        items, total = json.loads(raw)
    except (ValueError, TypeError) as e:
        logger.warning("home-cache: bad payload ignored: %s", e)
        return None
    return items, total


def set(key: str, items: list[dict], total: int, ttl: int = TTL_SECONDS) -> None:
    """写缓存（payload = [items_dump_list, total]）；失败静默跳过。"""
    try:
        _get_redis().set(key, json.dumps([items, total], ensure_ascii=False), ex=ttl)
    except Exception as e:  # noqa: BLE001
        logger.warning("home-cache: set failed, skip caching: %s", e)


def invalidate() -> None:
    """05 §6：商品增删改/上下架后主动 DEL 全部首页缓存 key。"""
    try:
        r = _get_redis()
        keys = list(r.scan_iter(match=KEY_PREFIX + "*"))
        if keys:
            r.delete(*keys)
    except Exception as e:  # noqa: BLE001
        logger.warning("home-cache: invalidate failed: %s", e)
