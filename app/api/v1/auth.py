"""认证路由（04 §3）：register / login / refresh / logout。"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.core.rate_limit import rl_login_ip, rl_write_ip
from app.schemas.auth import AuthResult, LoginIn, LogoutIn, RefreshIn, RefreshOut, RegisterIn
from app.services import auth_service

router = APIRouter()


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post("/register", response_model=AuthResult)
def register(
    data: RegisterIn,
    db: Session = Depends(get_db),
    _: None = Depends(rl_write_ip),
) -> AuthResult:
    return auth_service.register(db, data)


@router.post("/login", response_model=AuthResult)
def login(
    data: LoginIn,
    request: Request,
    db: Session = Depends(get_db),
    _: None = Depends(rl_login_ip),
) -> AuthResult:
    return auth_service.login(db, data, ip=_client_ip(request))


@router.post("/refresh", response_model=RefreshOut)
def refresh(data: RefreshIn, db: Session = Depends(get_db)) -> RefreshOut:
    return auth_service.refresh(db, data)


@router.post("/logout")
def logout(data: LogoutIn, db: Session = Depends(get_db)) -> dict:
    auth_service.logout(db, data.refresh_token)
    return {}
