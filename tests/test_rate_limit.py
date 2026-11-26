"""T10 接口限流（09 §2-T10）：四阈值 + 三态降级。打真实 mall_test + Redis。"""
import time

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.core import security, storage
from app.core.config import settings
from app.db.models import LoginFailure, Product, User

API = "/api/v1"

_CREATED_FILES: list[str] = []


@pytest.fixture(autouse=True)
def _cleanup_files():
    """每个测试后物理删除本模块创建的资源文件（conftest 只清库不清盘）。"""
    yield
    for rel in _CREATED_FILES:
        storage.delete_rel(rel)
    _CREATED_FILES.clear()


# ---- 辅助（对齐 test_orders.py / test_downloads.py 约定）----


def _sess(t):
    return t.session if hasattr(t, "session") else t


def _mk_user(target, *, username="alice", email=None, admin=False, active=True):
    db = _sess(target)
    u = User(
        username=username, email=email if email is not None else f"{username}@x.com",
        password_hash=security.hash_password("passw0rd"),
        is_admin=admin, is_active=active,
    )
    db.add(u); db.commit(); db.refresh(u)
    return u


def _auth(u: User):
    return {"Authorization": f"Bearer {security.create_access_token(u.id)}"}


def _mk_product(target, *, title="t", price=10000):
    """纯 DB 商品（下单阈值用例用，不落地文件）。"""
    db = _sess(target)
    p = Product(
        title=title, category="other", tags=[],
        price_cents=price, is_listed=True,
        file_url="downloads/x.zip", file_size=123, file_name="x.zip",
    )
    db.add(p); db.commit(); db.refresh(p)
    return p


FILE_BYTES = b"RLRATE" * 100


def _mk_file_product(target, *, title="t", price=10000):
    """带真实资源文件的商品（下载用例用）。"""
    db = _sess(target)
    name = f"rltest_{time.time_ns()}.zip"
    full = storage.root("downloads") / name
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_bytes(FILE_BYTES)
    rel = f"downloads/{name}"
    _CREATED_FILES.append(rel)
    p = Product(
        title=title, category="other", tags=[], price_cents=price, is_listed=True,
        file_url=rel, file_size=full.stat().st_size, file_name="rl.zip",
    )
    db.add(p); db.commit(); db.refresh(p)
    return p


def _mk_paid_order(client, *, username="alice"):
    """造一笔已核销(paid)订单，返回 (order_no, user)。"""
    from app.services import order_service

    u = _mk_user(client, username=username)
    p = _mk_file_product(client)
    no = client.post(f"{API}/orders", json={"product_id": p.id},
                     headers=_auth(u)).json()["order_no"]
    admin = _mk_user(client, username=f"adm_{username}", admin=True)
    order_service.confirm_order(_sess(client), admin_id=admin.id, ip="10.0.0.1",
                                order_no=no, pay_channel="wechat", note=None)
    return no, u


def _dead_redis(monkeypatch):
    """模拟 Redis 宕机：清缓存连接 + DSN 指向死端口（连接即 RedisError）。"""
    monkeypatch.setattr("app.core.deps._redis", None)
    monkeypatch.setattr(settings, "redis_dsn", "redis://:x@127.0.0.1:16399/0")


def _assert_rate_limited(r, retry_min=1):
    assert r.status_code == 429, r.text
    body = r.json()["error"]
    assert body["code"] == "RATE_LIMITED"
    assert int(r.headers["Retry-After"]) >= retry_min


# ---- 1. 四阈值（05 §5）：monkeypatch settings 压低阈值，conftest 用例间清 rl:* ----


def test_write_ip_rl_register(client, monkeypatch):
    """write/IP/60/min：注册为代表写接口，阈值 3 时第 4 次 → 429 + Retry-After。"""
    monkeypatch.setattr(settings, "rl_write_ip_per_min", 3)
    for i in range(3):
        r = client.post(f"{API}/auth/register", json={
            "username": f"rlw{i}", "password": "passw0rd", "password_confirm": "passw0rd"})
        assert r.status_code == 200, r.text
    r = client.post(f"{API}/auth/register", json={
        "username": "rlwX", "password": "passw0rd", "password_confirm": "passw0rd"})
    _assert_rate_limited(r)


def test_login_ip_rl(client, monkeypatch):
    """login/IP/5/min：限流依赖先于业务执行——错密码 401 放行 3 次，第 4 次直接 429。"""
    _mk_user(client, username="rllogin")
    monkeypatch.setattr(settings, "rl_login_ip_per_min", 3)
    for _ in range(3):
        r = client.post(f"{API}/auth/login",
                        json={"account": "rllogin", "password": "wrongpass1"})
        assert r.status_code == 401, r.text
    r = client.post(f"{API}/auth/login",
                    json={"account": "rllogin", "password": "wrongpass1"})
    _assert_rate_limited(r)


def test_order_ip_rl(client, monkeypatch):
    """order/IP/10/min：同用户同商品重复下单不拦截，阈值 3 时第 4 次 → 429。"""
    monkeypatch.setattr(settings, "rl_order_ip_per_min", 3)
    u = _mk_user(client, username="rlord")
    p = _mk_product(client)
    for _ in range(3):
        r = client.post(f"{API}/orders", json={"product_id": p.id}, headers=_auth(u))
        assert r.status_code == 201, r.text
    r = client.post(f"{API}/orders", json={"product_id": p.id}, headers=_auth(u))
    _assert_rate_limited(r)


def test_download_user_rl(client, monkeypatch):
    """download/用户id/20/min：阈值 3 时第 4 次签发 → 429。"""
    monkeypatch.setattr(settings, "rl_download_user_per_min", 3)
    no, u = _mk_paid_order(client, username="rldl")
    for i in range(3):
        r = client.get(f"{API}/orders/{no}/download", headers=_auth(u),
                       follow_redirects=False)
        assert r.status_code == 302, f"第 {i+1} 次应 302，实际 {r.status_code}"
    r = client.get(f"{API}/orders/{no}/download", headers=_auth(u),
                   follow_redirects=False)
    _assert_rate_limited(r)


# ---- 2. Redis 降级三态（05 §5）----


def test_login_degraded_db_fallback_429(client, monkeypatch):
    """Redis 挂 → DB 兜底：login_failures 近一窗达默认阈值 5 → 第 6 次 429。"""
    _dead_redis(monkeypatch)
    _mk_user(client, username="rldegr")
    limit = settings.rl_login_ip_per_min  # 默认 5，保持不动
    for _ in range(limit):
        r = client.post(f"{API}/auth/login",
                        json={"account": "rldegr", "password": "wrongpass1"})
        assert r.status_code == 401, r.text
    r = client.post(f"{API}/auth/login",
                    json={"account": "rldegr", "password": "wrongpass1"})
    _assert_rate_limited(r, retry_min=settings.rl_window_seconds)
    assert int(r.headers["Retry-After"]) == settings.rl_window_seconds
    n = client.session.scalar(select(func.count()).select_from(LoginFailure))
    assert n >= limit


def test_login_degraded_db_down_passthrough(client, monkeypatch):
    """Redis 挂 + DB 也挂 → 放行 + 告警（05 §5），超阈值仍 401 而非 429。"""
    _dead_redis(monkeypatch)

    def _boom(db, ip):  # 模拟 DB 兜底查询失败
        raise SQLAlchemyError("DB down")

    monkeypatch.setattr("app.core.rate_limit._fallback_login_count", _boom)
    _mk_user(client, username="rldegr2")
    for i in range(settings.rl_login_ip_per_min + 1):
        r = client.post(f"{API}/auth/login",
                        json={"account": "rldegr2", "password": "wrongpass1"})
        assert r.status_code == 401, f"第 {i+1} 次应 401（放行），实际 {r.status_code}"


def test_download_degraded_503_no_pass(client, monkeypatch):
    """Redis 挂 → 下载 503 QUOTA_UNAVAILABLE，不放行（05 §5）。"""
    _dead_redis(monkeypatch)
    no, u = _mk_paid_order(client, username="rldegr3")
    r = client.get(f"{API}/orders/{no}/download", headers=_auth(u),
                   follow_redirects=False)
    assert r.status_code == 503, r.text
    assert r.json()["error"]["code"] == "QUOTA_UNAVAILABLE"
