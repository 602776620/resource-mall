"""05 §7 后台任务（T11 补漏）：健康自检探活 + 每日 03:00 refresh_tokens 清理。

探活函数为纯函数（monkeypatch SessionLocal/get_redis 模拟 DB/Redis 故障）；
清理函数打真实 mall_test 验证幂等。
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core import security
from app.db.models import RefreshToken, User


def _mk_user(db, *, username="bob"):
    u = User(username=username, email=f"{username}@x.com", is_admin=False, is_active=True)
    u.password_hash = security.hash_password("passw0rd")
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def test_probe_health_all_ok():
    from app.main import probe_health

    assert probe_health() == {"db": "ok", "redis": "ok"}


def test_probe_health_db_fail(monkeypatch):
    import app.main as m

    def _boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(m, "SessionLocal", _boom)
    st = m.probe_health()
    assert st["db"] == "fail"
    assert st["redis"] == "ok"  # Redis 不受影响


def test_probe_health_redis_fail(monkeypatch):
    import app.main as m

    def _boom():
        raise RuntimeError("redis down")

    monkeypatch.setattr(m, "get_redis", _boom)
    st = m.probe_health()
    assert st["redis"] == "fail"
    assert st["db"] == "ok"


def test_cleanup_expired_refresh_tokens_idempotent(db):
    from app.main import cleanup_expired_refresh_tokens

    u = _mk_user(db)
    now = datetime.now(timezone.utc)
    expired = RefreshToken(user_id=u.id, token_hash="e" * 64, expires_at=now - timedelta(days=1))
    valid = RefreshToken(user_id=u.id, token_hash="f" * 64, expires_at=now + timedelta(days=1))
    db.add_all([expired, valid])
    db.commit()

    assert cleanup_expired_refresh_tokens(db) == 1
    rows = db.execute(select(RefreshToken)).scalars().all()
    assert [r.token_hash for r in rows] == ["f" * 64]  # 过期删、有效留
    assert cleanup_expired_refresh_tokens(db) == 0  # 幂等
