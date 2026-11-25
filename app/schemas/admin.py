"""管理后台响应模型（04 §6）：概览 / 用户 / 审计。"""
from pydantic import BaseModel

from app.db.models import AuditLog, User


class StatsOut(BaseModel):
    """概览四数（04 §6）：今日订单 / 待核销 / 在售商品 / 本周 GMV（分）。"""

    today_orders: int
    pending_review: int
    listed_products: int
    week_gmv_cents: int


class AdminUserOut(BaseModel):
    """用户列表行（04 §6）：基础信息 + 各自订单数。"""

    id: int
    username: str | None
    email: str | None
    is_admin: bool
    is_active: bool
    created_at: str
    order_count: int

    @classmethod
    def from_model(cls, u: User, order_count: int) -> "AdminUserOut":
        return cls(
            id=u.id,
            username=u.username,
            email=u.email,
            is_admin=u.is_admin,
            is_active=u.is_active,
            created_at=u.created_at.isoformat(),
            order_count=order_count,
        )


class AuditLogOut(BaseModel):
    """审计日志行（04 §6）：操作人用户名已 join，admin 被删时 admin_id 保留但 username=None。"""

    id: int
    admin_id: int | None
    admin_username: str | None
    action: str
    target_type: str | None
    target_id: int | None
    reason: str | None
    ip: str | None
    created_at: str

    @classmethod
    def from_model(cls, a: AuditLog, admin_username: str | None) -> "AuditLogOut":
        return cls(
            id=a.id,
            admin_id=a.admin_id,
            admin_username=admin_username,
            action=a.action,
            target_type=a.target_type,
            target_id=a.target_id,
            reason=a.reason,
            ip=str(a.ip) if a.ip is not None else None,
            created_at=a.created_at.isoformat(),
        )
