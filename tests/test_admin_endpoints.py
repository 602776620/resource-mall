"""T09 管理后台后端（09 §2-T09）：/admin 概览 /stats 四数 / 用户 /users（各自订单数 + keyword 模糊）/
启用禁用 /users/{id}/toggle（禁自己/最后一个管理员 409 + 审计 user.toggle）/ 审计 /audit
（action 过滤 + from/to 时间窗 + 分页倒序 + 操作人 join，admin 被删时 username=None）。打真实 mall_test 对拍。"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core import security
from app.db.models import AuditLog, Order, Product, User

API = "/api/v1"


# ---- 辅助（与 test_coupons.py 同源）----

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


def _mk_order(target, *, order_no, user, product, amount=10000, status="pending",
              created=None, paid_at=None, submitted=None):
    """直插订单；时间字段显式给定（created_at 无 Python 默认，测试需精确控制窗口）。"""
    db = _sess(target)
    now = datetime.now(timezone.utc)
    o = Order(
        order_no=order_no,
        user_id=user.id,
        product_id=product.id,
        product_title_snapshot=product.title,
        amount_cents=amount,
        original_cents=amount,
        pay_status=status,
        paid_submitted_at=submitted,
        paid_at=paid_at,
        created_at=created if created is not None else now,
        updated_at=now,
        expire_at=now + timedelta(minutes=30),
    )
    db.add(o); db.commit(); db.refresh(o)
    return o


def _mk_audit(db, *, action, created, admin_id=None, target_type=None, target_id=None, reason=None):
    a = AuditLog(
        action=action, admin_id=admin_id, target_type=target_type,
        target_id=target_id, reason=reason, created_at=created,
    )
    db.add(a); db.commit(); db.refresh(a)
    return a


def _auth(u: User):
    return {"Authorization": f"Bearer {security.create_access_token(u.id)}"}


# ---- 0. 守卫：未认证 401 / 非管理员 403（09 §2-T09 第 1 项，后端侧）----


def test_admin_endpoints_require_auth(client, db):
    for url in (f"{API}/admin/stats", f"{API}/admin/users",
                f"{API}/admin/users/1/toggle", f"{API}/admin/audit"):
        r = client.get(url) if url.endswith(("stats", "users", "audit")) else client.post(url)
        assert r.status_code == 401, url
        assert r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_admin_endpoints_require_admin(client, db):
    pleb = _mk_user(client, username="pleb", admin=False)
    for url in (f"{API}/admin/stats", f"{API}/admin/users",
                f"{API}/admin/users/1/toggle", f"{API}/admin/audit"):
        r = client.get(url, headers=_auth(pleb)) if url.endswith(("stats", "users", "audit")) \
            else client.post(url, headers=_auth(pleb))
        assert r.status_code == 403, url
        assert r.json()["error"]["code"] == "FORBIDDEN"


# ---- 1. 概览 /admin/stats（04 §6 / 09 §2-T09 第 3 项）----


def test_stats_exact_numbers(client, db):
    admin = _mk_user(client, username="boss", admin=True)
    p1 = _mk_product(client, title="listed-a")
    p2 = _mk_product(client, title="listed-b")
    _mk_product(client, title="hidden", listed=False)

    now = datetime.now(timezone.utc)
    u1 = _mk_user(client, username="u1")
    u2 = _mk_user(client, username="u2")
    u3 = _mk_user(client, username="u3")
    # a：今日下单且 1 天前支付 → 计今日订单 + 计本周 GMV
    _mk_order(client, order_no="RM20260101000000A001", user=u1, product=p1, amount=10000,
              status="paid", created=now, paid_at=now - timedelta(days=1))
    # b：pending 且已提交凭证 → 待核销（created 2 天前，避免计入今日订单）
    _mk_order(client, order_no="RM20260101000000A002", user=u2, product=p2,
              status="pending", created=now - timedelta(days=2), submitted=now - timedelta(hours=1))
    # c：pending 未提交凭证 → 不计（created 2 天前，避免计入今日订单）
    _mk_order(client, order_no="RM20260101000000A003", user=u3, product=p2, status="pending", created=now - timedelta(days=2))
    # d：8 天前支付 → 既不计今日也不计本周 GMV
    _mk_order(client, order_no="RM20260101000000A004", user=u1, product=p1, amount=5000,
              status="paid", created=now - timedelta(days=8), paid_at=now - timedelta(days=8))
    # e：已撤销（曾支付）→ 不计 GMV
    _mk_order(client, order_no="RM20260101000000A005", user=u2, product=p1, amount=2000,
              status="revoked", created=now - timedelta(days=2), paid_at=now - timedelta(days=1))

    r = client.get(f"{API}/admin/stats", headers=_auth(admin))
    assert r.status_code == 200, r.text
    assert r.json() == {
        "today_orders": 1,
        "pending_review": 1,
        "listed_products": 2,
        "week_gmv_cents": 10000,
    }


# ---- 2. 用户列表 /admin/users（04 §6）----


def test_list_users_order_count_and_keyword(client, db):
    admin = _mk_user(client, username="boss", admin=True)
    bob = _mk_user(client, username="bob", email="bob@corp.com")
    carol = _mk_user(client, username="carol", email="carol@corp.com")
    p = _mk_product(client, title="res")
    _mk_order(client, order_no="RM20260101000000B001", user=bob, product=p)
    _mk_order(client, order_no="RM20260101000000B002", user=bob, product=p)

    r = client.get(f"{API}/admin/users", headers=_auth(admin))
    assert r.status_code == 200, r.text
    by_name = {i["username"]: i for i in r.json()}
    assert by_name["bob"]["order_count"] == 2
    assert by_name["carol"]["order_count"] == 0
    assert by_name["boss"]["is_admin"] is True
    assert by_name["bob"]["is_active"] is True

    # keyword 模糊命中 username
    r2 = client.get(f"{API}/admin/users", params={"keyword": "bob"}, headers=_auth(admin)).json()
    assert [i["username"] for i in r2] == ["bob"]
    # keyword 模糊命中 email
    r3 = client.get(f"{API}/admin/users", params={"keyword": "corp"}, headers=_auth(admin)).json()
    assert sorted(i["username"] for i in r3) == ["bob", "carol"]


# ---- 3. 启用禁用 /admin/users/{id}/toggle（04 §6）----


def test_toggle_disables_and_records_audit(client, db):
    admin = _mk_user(client, username="boss", admin=True)
    target = _mk_user(client, username="victim")

    r = client.post(f"{API}/admin/users/{target.id}/toggle", headers=_auth(admin))
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is False
    log = db.execute(select(AuditLog).where(AuditLog.action == "user.toggle")).scalars().one()
    assert log.admin_id == admin.id
    assert log.target_type == "user"
    assert log.target_id == target.id
    assert log.reason == "禁用"

    # 再翻转为启用，审计 reason=启用
    r2 = client.post(f"{API}/admin/users/{target.id}/toggle", headers=_auth(admin))
    assert r2.json()["is_active"] is True
    logs = db.execute(
        select(AuditLog).where(AuditLog.action == "user.toggle").order_by(AuditLog.id)
    ).scalars().all()
    assert [l.reason for l in logs] == ["禁用", "启用"]


def test_toggle_self_forbidden(client, db):
    admin = _mk_user(client, username="boss", admin=True)
    r = client.post(f"{API}/admin/users/{admin.id}/toggle", headers=_auth(admin))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CONFLICT"


def test_toggle_last_active_admin_forbidden(client, db):
    boss = _mk_user(client, username="boss1", admin=True)
    r = client.post(f"{API}/admin/users/{boss.id}/toggle", headers=_auth(boss))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CONFLICT"


def test_toggle_other_admin_allowed_when_another_admin_active(client, db):
    boss1 = _mk_user(client, username="boss1", admin=True)
    boss2 = _mk_user(client, username="boss2", admin=True)
    r = client.post(f"{API}/admin/users/{boss2.id}/toggle", headers=_auth(boss1))
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is False


def test_toggle_missing_user_404(client, db):
    admin = _mk_user(client, username="boss", admin=True)
    r = client.post(f"{API}/admin/users/99999/toggle", headers=_auth(admin))
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


# ---- 4. 审计 /admin/audit（04 §6）----


def test_audit_filters_window_pagination_and_username(client, db):
    admin = _mk_user(client, username="auditboss", admin=True)
    now = datetime.now(timezone.utc)
    r1 = _mk_audit(db, action="order.confirm", admin_id=admin.id, created=now - timedelta(days=3))
    r2 = _mk_audit(db, action="user.toggle", admin_id=admin.id,
                   created=now - timedelta(days=1), target_type="user", reason="禁用")
    r3 = _mk_audit(db, action="coupon.create", admin_id=None,
                   created=now - timedelta(hours=2), reason="批量生成 1 张")
    r4 = _mk_audit(db, action="user.toggle", admin_id=admin.id, created=now - timedelta(hours=1))
    h = _auth(admin)

    # 全量：total=4，按 created_at 倒序；admin_id=None 时 admin_username=None
    body = client.get(f"{API}/admin/audit", headers=h).json()
    assert body["total"] == 4
    assert [i["id"] for i in body["items"]] == [r4.id, r3.id, r2.id, r1.id]
    assert body["items"][0]["admin_username"] == "auditboss"
    assert body["items"][1]["admin_id"] is None
    assert body["items"][1]["admin_username"] is None

    # action 精确过滤
    w = client.get(f"{API}/admin/audit", params={"action": "user.toggle"}, headers=h).json()
    assert w["total"] == 2
    assert [i["id"] for i in w["items"]] == [r4.id, r2.id]

    # 时间窗 [from, to)：仅含 r2（now-1d）
    frm = (now - timedelta(days=1.2)).isoformat()
    to = (now - timedelta(days=0.8)).isoformat()
    w2 = client.get(f"{API}/admin/audit", params={"from": frm, "to": to}, headers=h).json()
    assert w2["total"] == 1
    assert [i["id"] for i in w2["items"]] == [r2.id]

    # 坏时间 → 422 VALIDATION
    bad = client.get(f"{API}/admin/audit", params={"from": "not-a-date"}, headers=h)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION"

    # 分页：每页 2 条
    p1 = client.get(f"{API}/admin/audit", params={"page": 1, "page_size": 2}, headers=h).json()
    assert [i["id"] for i in p1["items"]] == [r4.id, r3.id]
    assert p1["total"] == 4
    p2 = client.get(f"{API}/admin/audit", params={"page": 2, "page_size": 2}, headers=h).json()
    assert [i["id"] for i in p2["items"]] == [r2.id, r1.id]
    p3 = client.get(f"{API}/admin/audit", params={"page": 3, "page_size": 2}, headers=h).json()
    assert p3["items"] == []
