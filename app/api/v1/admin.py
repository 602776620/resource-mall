"""管理后台路由（04 §6）：概览 /stats、用户 /users、审计 /audit。T09。"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_admin
from app.core.exceptions import BizError
from app.core.rate_limit import rl_write_ip
from app.db.models import AuditLog, Order, Product, User
from app.schemas.admin import AdminUserOut, AuditLogOut, StatsOut
from app.schemas.product import Paged
from app.services import audit_service

admin_router = APIRouter(dependencies=[Depends(require_admin)])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _parse_iso(s: str, field: str) -> datetime:
    """ISO 8601 字符串 → aware datetime（兼容 Z 后缀）；失败 → 422 VALIDATION。"""
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise BizError(f"时间格式错误：{field}", status=422, code="VALIDATION") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


@admin_router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db)) -> StatsOut:
    """概览四数（04 §6）：今日订单 / 待核销（pending 且已提交凭证）/ 在售商品 / 近 7 天 GMV（分）。"""
    now = _utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_ago = now - timedelta(days=7)

    today_orders = (
        db.execute(
            select(func.count(Order.id)).where(Order.created_at >= today_start)
        ).scalar()
        or 0
    )
    pending_review = (
        db.execute(
            select(func.count(Order.id)).where(
                Order.pay_status == "pending",
                Order.paid_submitted_at.is_not(None),
            )
        ).scalar()
        or 0
    )
    listed_products = (
        db.execute(
            select(func.count(Product.id)).where(Product.is_listed.is_(True))
        ).scalar()
        or 0
    )
    week_gmv_cents = (
        db.execute(
            select(func.sum(Order.amount_cents)).where(
                Order.pay_status == "paid",
                Order.paid_at >= week_ago,
            )
        ).scalar()
        or 0
    )
    return StatsOut(
        today_orders=today_orders,
        pending_review=pending_review,
        listed_products=listed_products,
        week_gmv_cents=int(week_gmv_cents),
    )


@admin_router.get("/users", response_model=list[AdminUserOut])
def list_users(
    keyword: str | None = Query(None),
    db: Session = Depends(get_db),
) -> list[AdminUserOut]:
    """用户列表（04 §6）：?keyword= 模糊匹配 username/email；带各自订单数。"""
    q = select(User)
    if keyword:
        like = f"%{keyword}%"
        q = q.where(or_(User.username.ilike(like), User.email.ilike(like)))
    users = db.execute(q.order_by(User.created_at, User.id)).scalars().all()

    counts: dict[int, int] = dict(
        db.execute(
            select(Order.user_id, func.count(Order.id)).group_by(Order.user_id)
        ).all()
    )
    return [AdminUserOut.from_model(u, counts.get(u.id, 0)) for u in users]


@admin_router.post("/users/{user_id}/toggle", response_model=AdminUserOut)
def toggle_user(
    user_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    _: None = Depends(rl_write_ip),
) -> AdminUserOut:
    """启用/禁用用户（04 §6）：仅翻转 is_active；禁禁用自己 / 最后一个启用管理员（409）；审计 user.toggle。"""
    target = db.get(User, user_id)
    if target is None:
        raise BizError("用户不存在", status=404, code="NOT_FOUND")
    if target.id == admin.id:
        raise BizError("不能禁用自己的账号", status=409, code="CONFLICT")

    will_disable = target.is_active
    if will_disable and target.is_admin:
        others = (
            db.execute(
                select(func.count(User.id)).where(
                    User.is_admin.is_(True),
                    User.is_active.is_(True),
                    User.id != target.id,
                )
            ).scalar()
            or 0
        )
        if others == 0:
            raise BizError("不能禁用最后一个启用的管理员", status=409, code="CONFLICT")

    target.is_active = not target.is_active
    audit_service.record(
        db,
        admin_id=admin.id,
        action="user.toggle",
        target_type="user",
        target_id=target.id,
        reason="禁用" if will_disable else "启用",
        ip=_client_ip(request),
    )
    db.commit()
    db.refresh(target)

    counts: dict[int, int] = dict(
        db.execute(
            select(Order.user_id, func.count(Order.id)).group_by(Order.user_id)
        ).all()
    )
    return AdminUserOut.from_model(target, counts.get(target.id, 0))


@admin_router.get("/audit", response_model=Paged)
def list_audit(
    action: str | None = Query(None),
    from_: str | None = Query(None, alias="from"),
    to: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> Paged:
    """审计日志（04 §6）：?action= 精确过滤；from/to 为 ISO 时间窗（[from, to)）；分页倒序。"""
    q = select(AuditLog)
    if action:
        q = q.where(AuditLog.action == action)
    if from_ is not None:
        q = q.where(AuditLog.created_at >= _parse_iso(from_, "from"))
    if to is not None:
        q = q.where(AuditLog.created_at < _parse_iso(to, "to"))

    total = (
        db.execute(select(func.count()).select_from(q.subquery())).scalar() or 0
    )
    rows = (
        db.execute(
            q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
        .scalars()
        .all()
    )

    admin_ids = sorted({a.admin_id for a in rows if a.admin_id is not None})
    usernames: dict[int, str | None] = {}
    if admin_ids:
        usernames = dict(
            db.execute(
                select(User.id, User.username).where(User.id.in_(admin_ids))
            ).all()
        )
    return Paged(
        items=[
            AuditLogOut.from_model(a, usernames.get(a.admin_id) if a.admin_id is not None else None)
            .model_dump()
            for a in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
