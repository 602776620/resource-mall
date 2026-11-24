"""券码 schemas（04 §6 后台 + §4 预检）。

09 §2-T08：批量生成 1~100，code 唯一 C+11 位；percent 值 1~95。
"""
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class CouponCreateIn(BaseModel):
    """后台批量生成入参（04 §6）。"""

    type: Literal["fixed", "percent"]
    value: int = Field(gt=0)
    max_uses: int = Field(ge=1)
    valid_from: datetime
    valid_to: datetime
    count: int = Field(ge=1, le=100)

    @model_validator(mode="after")
    def _check_value_range(self) -> "CouponCreateIn":
        if self.type == "percent" and not (1 <= self.value <= 95):
            raise ValueError("percent 券 value 必须为 1~95")
        if self.valid_to <= self.valid_from:
            raise ValueError("valid_to 必须晚于 valid_from")
        return self


class CouponOut(BaseModel):
    """券列表行（04 §6 GET /admin/coupons）。datetime 按仓库惯例输出 isoformat 字符串。"""

    code: str
    type: str
    value: int
    max_uses: int
    used_count: int
    valid_from: str
    valid_to: str
    is_active: bool
    created_at: str

    @classmethod
    def from_model(cls, c) -> "CouponOut":
        return cls(
            code=c.code,
            type=c.type,
            value=c.value,
            max_uses=c.max_uses,
            used_count=c.used_count,
            valid_from=c.valid_from.isoformat(),
            valid_to=c.valid_to.isoformat(),
            is_active=c.is_active,
            created_at=c.created_at.isoformat(),
        )


class CouponUsageOut(BaseModel):
    """使用明细行（04 §6 GET /admin/coupons/{code}/usages）。"""

    order_no: str
    username: str | None
    discount_cents: int
    used_at: str


class CouponBatchOut(BaseModel):
    """批量生成响应：201 {codes:[...]}（04 §6）。"""

    codes: list[str]
