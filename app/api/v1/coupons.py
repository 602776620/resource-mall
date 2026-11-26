"""券码路由（04 §4 预检 + §6 后台：批量生成/停用/使用明细，T08）。"""
import secrets
import string
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_admin
from app.core.exceptions import BizError
from app.core.rate_limit import rl_write_ip
from app.db.models import Coupon, CouponUsage, Order, User
from app.schemas.coupon import (
    CouponBatchOut,
    CouponCreateIn,
    CouponOut,
    CouponUsageOut,
)
from app.schemas.order import CouponCheckOut
from app.services import audit_service

router = APIRouter()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@router.get("/coupons/{code}", response_model=CouponCheckOut, response_model_exclude_none=True)
def check_coupon(code: str, db: Session = Depends(get_db)) -> CouponCheckOut:
    """有效性预检（04 §4）：只给 valid 布尔 + 类型/值，不暴露已用次数/原因明细（防探测）。
    invalid 时 type/value 省略（exclude_none），响应恒为 {"valid": false}。"""
    c = db.get(Coupon, code)
    now_valid = (
        c is not None
        and c.is_active
        and c.used_count < c.max_uses
        and c.valid_from <= _utcnow()
        and c.valid_to >= _utcnow()
    )
    if not now_valid:
        # 统一措辞，不区分「不存在/停用/超量/过期」
        return CouponCheckOut(valid=False)
    return CouponCheckOut(valid=True, type=c.type, value=c.value)


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _gen_code(existing: set[str]) -> str:
    """C + 11 位大写字母数字（03 §1 / 09 §2-T08），内存去重。"""
    alphabet = string.ascii_uppercase + string.digits
    while True:
        code = "C" + "".join(secrets.choice(alphabet) for _ in range(11))
        if code not in existing:
            return code


# ---- 管理端（04 §6，需管理员；06 §1 红线 1）----

admin_router = APIRouter(dependencies=[Depends(require_admin)])


@admin_router.post("", response_model=CouponBatchOut, status_code=201)
def create_coupons(
    data: CouponCreateIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    _: None = Depends(rl_write_ip),
) -> CouponBatchOut:
    """批量生成 1~100 张券（04 §6）：code 唯一 C+11 位；审计 coupon.create。"""
    # 先在 DB 侧取已有 code 全集做去重（必须在 add() 之前：
    # SQLAlchemy 自动 flush 会在后续 SELECT 前把本批 INSERT 刷进事务，导致查重误判）
    existing: set[str] = set(db.execute(select(Coupon.code)).scalars().all())
    codes: list[str] = []
    for _ in range(data.count):
        code = _gen_code(existing)
        existing.add(code)
        codes.append(code)
        db.add(
            Coupon(
                code=code,
                type=data.type,
                value=data.value,
                max_uses=data.max_uses,
                used_count=0,
                valid_from=data.valid_from,
                valid_to=data.valid_to,
                is_active=True,
                created_by=admin.id,
            )
        )
    audit_service.record(
        db,
        admin_id=admin.id,
        action="coupon.create",
        target_type="coupon",
        reason=f"批量生成 {data.count} 张 {data.type} 券（value={data.value}，max_uses={data.max_uses}）",
        ip=_client_ip(request),
    )
    db.commit()
    # 与生成顺序无关；按 codes 原样返回
    return CouponBatchOut(codes=codes)


@admin_router.get("", response_model=list[CouponOut])
def list_coupons(
    active: bool | None = Query(None),
    db: Session = Depends(get_db),
) -> list[CouponOut]:
    """券列表（04 §6）：?active= 过滤 is_active。"""
    q = select(Coupon)
    if active is not None:
        q = q.where(Coupon.is_active == active)
    rows = db.execute(q.order_by(Coupon.created_at, Coupon.code)).scalars().all()
    return [CouponOut.from_model(c) for c in rows]


@admin_router.post("/{code}/disable", response_model=CouponOut)
def disable_coupon(
    code: str,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    _: None = Depends(rl_write_ip),
) -> CouponOut:
    """停用券（04 §6）：is_active=false，已用订单/明细不受影响；审计 coupon.disable。"""
    c = db.get(Coupon, code)
    if c is None:
        raise BizError("券不存在", status=404, code="COUPON_NOT_FOUND")
    c.is_active = False
    audit_service.record(
        db,
        admin_id=admin.id,
        action="coupon.disable",
        target_type="coupon",
        reason=code,
        ip=_client_ip(request),
    )
    db.commit()
    db.refresh(c)
    return CouponOut.from_model(c)


@admin_router.get("/{code}/usages", response_model=list[CouponUsageOut])
def coupon_usages(code: str, db: Session = Depends(get_db)) -> list[CouponUsageOut]:
    """使用明细（04 §6）：[{order_no, username, discount_cents, used_at}]，与 coupon_usages 一致。"""
    if db.get(Coupon, code) is None:
        raise BizError("券不存在", status=404, code="COUPON_NOT_FOUND")
    rows = (
        db.execute(
            select(Order.order_no, User.username, CouponUsage.discount_cents, CouponUsage.used_at)
            .join(Order, Order.id == CouponUsage.order_id)
            .join(User, User.id == Order.user_id)
            .where(CouponUsage.code == code)
            .order_by(CouponUsage.used_at, CouponUsage.id)
        )
        .all()
    )
    return [
        CouponUsageOut(order_no=order_no, username=username, discount_cents=disc, used_at=at.isoformat())
        for order_no, username, disc, at in rows
    ]
