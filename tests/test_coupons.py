"""T08 券码（09 §2-T08 / §1 P4-1）：批量生成 1~100（code 唯一 C+11 位）/ 预检不泄漏明细 /
停用后不可用且已用订单不受影响 / 使用明细与 coupon_usages 一致 / 审计 / P4-1 并发恰好 3 成功。
打真实 mall_test 对拍。"""
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core import security
from app.db.models import AuditLog, Coupon, CouponUsage, Order, Product, User

API = "/api/v1"


# ---- 辅助（与 test_orders.py 同源）----

def _sess(t):
    return t.session if hasattr(t, "session") else t


def _mk_user(target, *, username="alice", email=None, admin=False, active=True):
    """email 缺省由 username 派生，保证同一测试内多用户不撞 uq_users_email。"""
    db = _sess(target)
    u = User(
        username=username, email=email if email is not None else f"{username}@x.com",
        password_hash=security.hash_password("passw0rd"),
        is_admin=admin, is_active=active,
    )
    db.add(u); db.commit(); db.refresh(u)
    return u


def _mk_product(target, *, title="t", price=10000, listed=True, cover=None):
    db = _sess(target)
    p = Product(
        title=title, category="other", tags=[],
        price_cents=price, is_listed=listed,
        file_url="downloads/x.zip" if listed else None,
        file_size=123 if listed else None,
        file_name="x.zip" if listed else None,
        cover_image=cover,
    )
    db.add(p); db.commit(); db.refresh(p)
    return p


def _mk_coupon(target, *, code="CAAAAAAAAAA", ctype="fixed", value=1000,
               max_uses=1, active=True, used=0, from_offset=-1, to_offset=1):
    """from_offset/to_offset 为相对 now 的天数偏移（默认 [-1, +1] 即当前有效）。"""
    db = _sess(target)
    now = datetime.now(timezone.utc)
    vf = now + timedelta(days=from_offset)
    vt = now + timedelta(days=to_offset)
    admin = _mk_user(target, username=f"cpadmin{code}", admin=True)
    c = Coupon(
        code=code, type=ctype, value=value, max_uses=max_uses, used_count=used,
        valid_from=vf, valid_to=vt, is_active=active, created_by=admin.id,
    )
    db.add(c); db.commit(); db.refresh(c)
    return c


def _auth(u: User):
    return {"Authorization": f"Bearer {security.create_access_token(u.id)}"}


def _gen_payload(count=5, *, ctype="fixed", value=1000, max_uses=5):
    now = datetime.now(timezone.utc)
    return {
        "type": ctype,
        "value": value,
        "max_uses": max_uses,
        "valid_from": (now - timedelta(days=1)).isoformat(),
        "valid_to": (now + timedelta(days=7)).isoformat(),
        "count": count,
    }


def _gen_one(client, admin, **kw):
    """经后台 API 生成 1 张券，返回其 code。"""
    r = client.post(f"{API}/admin/coupons", json=_gen_payload(1, **kw), headers=_auth(admin))
    assert r.status_code == 201, r.text
    assert len(r.json()["codes"]) == 1
    return r.json()["codes"][0]


# ---- 1. 批量生成（09 §2-T08 第 1 项）----


def test_batch_generate_100_unique_format_and_audit(client, db):
    """批量生成 1~100 张：code 唯一、C+11 位大写字母数字、DB 状态正确、审计恰 1 条。"""
    admin = _mk_user(client, username="boss1", admin=True)
    r = client.post(f"{API}/admin/coupons", json=_gen_payload(count=100), headers=_auth(admin))
    assert r.status_code == 201, r.text
    body = r.json()
    assert set(body) == {"codes"}
    codes = body["codes"]
    assert len(codes) == 100
    assert len(set(codes)) == 100, "code 必须唯一"
    for c in codes:
        assert re.fullmatch(r"C[A-Z0-9]{11}", c), c

    db.expire_all()
    rows = db.execute(select(Coupon)).scalars().all()
    assert len(rows) == 100
    for c in rows:
        assert c.used_count == 0
        assert c.is_active is True
        assert c.created_by == admin.id
        assert c.type == "fixed"
        assert c.value == 1000
        assert c.max_uses == 5

    logs = db.execute(
        select(AuditLog).where(AuditLog.action == "coupon.create")
    ).scalars().all()
    assert len(logs) == 1
    assert logs[0].admin_id == admin.id
    assert logs[0].target_type == "coupon"


def test_batch_generate_invalid_payloads_rejected(client, db):
    """count 越界 / percent value 越界 / max_uses=0 / 非法 type / 有效期倒挂 → 422。"""
    admin = _mk_user(client, username="boss2", admin=True)
    bad = [
        dict(count=0),
        dict(count=101),
        dict(ctype="percent", value=96),
        dict(ctype="percent", value=0),
        dict(max_uses=0),
    ]
    for kw in bad:
        r = client.post(f"{API}/admin/coupons", json=_gen_payload(**kw), headers=_auth(admin))
        assert r.status_code == 422, (kw, r.text)

    # 非法 type（schema Literal 之外）
    p = _gen_payload()
    p["type"] = "bogus"
    assert client.post(f"{API}/admin/coupons", json=p, headers=_auth(admin)).status_code == 422

    # valid_to <= valid_from
    p = _gen_payload()
    p["valid_to"] = p["valid_from"]
    assert client.post(f"{API}/admin/coupons", json=p, headers=_auth(admin)).status_code == 422

    db.expire_all()
    assert db.execute(select(Coupon)).scalars().all() == []


def test_admin_endpoints_require_admin(client, db):
    """后台端点：无 token 401 UNAUTHENTICATED；普通用户 403 FORBIDDEN。"""
    p = _gen_payload()
    r = client.post(f"{API}/admin/coupons", json=p)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"

    u = _mk_user(client, username="plain1")
    h = _auth(u)
    assert client.post(f"{API}/admin/coupons", json=p, headers=h).status_code == 403
    assert client.get(f"{API}/admin/coupons", headers=h).status_code == 403
    assert client.post(f"{API}/admin/coupons/CZZZZZZZZZZ/disable", headers=h).status_code == 403
    assert client.get(f"{API}/admin/coupons/CZZZZZZZZZZ/usages", headers=h).status_code == 403


# ---- 2. 预检不泄漏明细（09 §2-T08 第 2 项）----


def test_precheck_no_detail_leak(client, db):
    """GET /coupons/{code} 只给 valid（+type/value）；不存在/超量统一 {"valid": false}，
    不暴露 used_count / 原因（防探测）。"""
    admin = _mk_user(client, username="boss3", admin=True)
    code = _gen_one(client, admin, ctype="percent", value=20, max_uses=3)

    r = client.get(f"{API}/coupons/{code}")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"valid", "type", "value"}
    assert body["valid"] is True
    assert body["type"] == "percent"
    assert body["value"] == 20

    r = client.get(f"{API}/coupons/CDOESNOT0001")
    assert r.status_code == 200
    assert r.json() == {"valid": False}


# ---- 3. 停用（09 §2-T08 第 3 项）----


def test_disable_blocks_further_use_but_keeps_used(client, db):
    """停用后预检 invalid、新单 409 COUPON_INVALID；已核销订单状态与抵扣不受影响。"""
    admin = _mk_user(client, username="boss4", admin=True)
    code = _gen_one(client, admin, value=1000, max_uses=3)

    buyer = _mk_user(client, username="d1buyer1")
    p = _mk_product(client, price=10000)
    r = client.post(f"{API}/orders", json={"product_id": p.id, "coupon_code": code},
                    headers=_auth(buyer))
    assert r.status_code == 201, r.text
    no = r.json()["order_no"]
    assert r.json()["discount_cents"] == 1000

    r = client.post(f"{API}/admin/orders/{no}/confirm",
                    json={"pay_channel": "wechat"}, headers=_auth(admin))
    assert r.status_code == 200, r.text
    assert r.json()["pay_status"] == "paid"

    r = client.post(f"{API}/admin/coupons/{code}/disable", headers=_auth(admin))
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is False

    # 预检失效
    assert client.get(f"{API}/coupons/{code}").json()["valid"] is False

    # 他人再下单 → 409 COUPON_INVALID
    b2 = _mk_user(client, username="d1buyer2")
    r = client.post(f"{API}/orders", json={"product_id": p.id, "coupon_code": code},
                    headers=_auth(b2))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "COUPON_INVALID"

    # 原订单不受影响（买家视角）
    r = client.get(f"{API}/orders/{no}", headers=_auth(buyer))
    assert r.status_code == 200
    assert r.json()["pay_status"] == "paid"
    assert r.json()["discount_cents"] == 1000

    # 使用明细仍在
    r = client.get(f"{API}/admin/coupons/{code}/usages", headers=_auth(admin))
    assert r.status_code == 200
    assert [u["order_no"] for u in r.json()] == [no]

    db.expire_all()
    logs = db.execute(
        select(AuditLog).where(AuditLog.action == "coupon.disable")
    ).scalars().all()
    assert len(logs) == 1
    assert logs[0].admin_id == admin.id


def test_disable_and_usages_missing_coupon_404(client, db):
    admin = _mk_user(client, username="boss5", admin=True)
    r = client.post(f"{API}/admin/coupons/CZZZZZZZZZZ/disable", headers=_auth(admin))
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "COUPON_NOT_FOUND"
    r = client.get(f"{API}/admin/coupons/CZZZZZZZZZZ/usages", headers=_auth(admin))
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "COUPON_NOT_FOUND"


def test_list_active_filter(client, db):
    """GET /admin/coupons?active=true/false 精确过滤 is_active。"""
    admin = _mk_user(client, username="boss6", admin=True)
    c1 = _gen_one(client, admin, value=100)
    c2 = _gen_one(client, admin, value=200)
    r = client.post(f"{API}/admin/coupons/{c2}/disable", headers=_auth(admin))
    assert r.status_code == 200

    h = _auth(admin)
    body = client.get(f"{API}/admin/coupons", headers=h).json()
    assert sorted(x["code"] for x in body) == sorted([c1, c2])
    assert {x["code"] for x in client.get(f"{API}/admin/coupons?active=true", headers=h).json()} == {c1}
    assert {x["code"] for x in client.get(f"{API}/admin/coupons?active=false", headers=h).json()} == {c2}


# ---- 4. 使用明细与 coupon_usages 一致（09 §2-T08 第 4 项）----


def test_usages_match_db_rows(client, db):
    admin = _mk_user(client, username="boss7", admin=True)
    code = _gen_one(client, admin, value=1500, max_uses=3)
    p = _mk_product(client, price=10000)

    expected = []
    for i in (1, 2):
        u = _mk_user(client, username=f"ubuyer{i}")
        r = client.post(f"{API}/orders", json={"product_id": p.id, "coupon_code": code},
                        headers=_auth(u))
        assert r.status_code == 201, r.text
        expected.append((r.json()["order_no"], u.username, 1500))

    r = client.get(f"{API}/admin/coupons/{code}/usages", headers=_auth(admin))
    assert r.status_code == 200
    rows = [(x["order_no"], x["username"], x["discount_cents"]) for x in r.json()]
    assert sorted(rows) == sorted(expected)
    for x in r.json():
        assert re.fullmatch(r"C[A-Z0-9]{11}", code)  # code 格式回归
        assert x["used_at"]


# ---- 5. P4-1 并发（09 §1 P4 / §3：线程池 + 真实连接池，恰好 N 成功，禁止模糊断言）----


def test_concurrent_10_use_exactly_3_ok(client, db):
    """同券 max_uses=3，10 并发不同用户下单 → 恰 3 成功、7 个 409（原子试扣 rowcount 对账）。

    每线程独立 Session 但共用 engine 连接池（09 §3 要求，不 mock DB）。
    """
    from concurrent.futures import ThreadPoolExecutor

    from app.core.exceptions import BizError
    from app.db.base import SessionLocal
    from app.services import order_service

    p = _mk_product(client, price=10000)
    c = _mk_coupon(client, code="CP4CONCUR1XY", value=1000, max_uses=3)
    users = [_mk_user(client, username=f"p4buyer{i}") for i in range(10)]

    def _one(i: int) -> str:
        s = SessionLocal()
        try:
            order_service.create_order(
                s, user_id=users[i].id, product_id=p.id, coupon_code=c.code
            )
            return "ok"
        except BizError as e:
            return f"err:{e.status}"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=10) as ex:
        results = list(ex.map(_one, range(10)))

    ok = results.count("ok")
    limited = results.count("err:409")
    assert ok == 3, f"恰好 3 成功，实际 {ok}：{sorted(set(results))}"
    assert limited == 7, f"恰好 7 个 409，实际 {limited}：{sorted(set(results))}"

    db.expire_all()
    c2 = db.get(Coupon, c.code)
    assert c2.used_count == 3
    usages = db.execute(
        select(CouponUsage).where(CouponUsage.code == c.code)
    ).scalars().all()
    assert len(usages) == 3
