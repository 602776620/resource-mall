"""05 §6 首页列表缓存（T11 补漏）：TTL 120s / 命中返回旧值 / 管理端变更主动 DEL /
Redis 故障降级直查 DB。

缓存 key 为查询条件维度（cache:home:<sha1[:16]>）；conftest autouse fixture
在用例间清理 cache:home:*，保证隔离。
"""
from app.core import security
from app.db.models import Product, User

API = "/api/v1"


def _mk(db, *, title="t", category="other", price=100, listed=True, tags=None, created=None):
    p = Product(
        title=title,
        category=category,
        tags=tags or [],
        price_cents=price,
        is_listed=listed,
    )
    if created is not None:
        p.created_at = created
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def _mk_admin(db, *, username="alice"):
    u = User(username=username, email=f"{username}@x.com", is_admin=True, is_active=True)
    u.password_hash = security.hash_password("passw0rd")
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _admin_headers(client) -> dict:
    tokens = client.post(
        f"{API}/auth/login", json={"account": "alice", "password": "passw0rd"}
    ).json()["tokens"]
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_cache_written_with_ttl(client):
    db = client.session
    _mk(db, title="P1", category="tutorial")
    r = client.get(f"{API}/products", params={"page_size": 10})
    assert r.status_code == 200
    assert r.json()["total"] == 1

    from app.core.deps import get_redis

    rds = get_redis()
    keys = list(rds.scan_iter("cache:home:*"))
    assert len(keys) == 1
    assert 0 < rds.ttl(keys[0]) <= 120  # 05 §6：TTL 120s


def test_cache_hit_serves_stale_until_invalidated(client):
    db = client.session
    _mk(db, title="P1", category="tutorial")
    q = {"page_size": 10}
    assert client.get(f"{API}/products", params=q).json()["total"] == 1

    # 绕过管理接口直连 DB 加一条（不触发主动 DEL）→ 命中仍返回旧值
    _mk(db, title="P2", category="tutorial")
    body = client.get(f"{API}/products", params=q).json()
    assert body["total"] == 1
    assert {it["title"] for it in body["items"]} == {"P1"}


def test_admin_change_invalidates_cache(client):
    db = client.session
    p = _mk(db, title="P1", category="tutorial", listed=True)
    q = {"page_size": 10}
    assert client.get(f"{API}/products", params=q).json()["total"] == 1

    _mk_admin(db)
    headers = _admin_headers(client)
    r = client.post(f"{API}/admin/products/{p.id}/unlist", headers=headers)
    assert r.status_code == 200, r.text

    # 主动 DEL → 重查 DB，下架后前台不可见
    body = client.get(f"{API}/products", params=q).json()
    assert body["total"] == 0


def test_redis_down_degrades_to_db(client, monkeypatch):
    import app.core.home_cache as hc

    def _boom():
        raise RuntimeError("redis down")

    monkeypatch.setattr(hc, "_get_redis", _boom)

    db = client.session
    _mk(db, title="P1", category="tutorial")
    r = client.get(f"{API}/products", params={"page_size": 10})
    assert r.status_code == 200  # 降级直查 DB，首页不受影响
    assert r.json()["total"] == 1
