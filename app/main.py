"""FastAPI 入口：create_app + 全局 handler + 健康检查（08 §7）+ 后台任务（05 §7）。"""
import asyncio
import contextlib
import logging
from datetime import datetime, timedelta
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, text
from sqlalchemy.orm import Session

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.deps import get_redis
from app.core.exceptions import register_exception_handlers
from app.db.base import SessionLocal
from app.db.models import RefreshToken

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")


async def _order_expiry_loop() -> None:
    """订单超时取消任务（05 §7）：每 60s 扫描 pending 且过期 → cancelled（含券回滚）。幂等、单实例。

    DB 操作为同步，放到线程池避免阻塞事件循环；异常吞掉记日志（任务不能崩）。
    """
    from app.services import order_service

    while True:
        await asyncio.sleep(60)  # 05 §7：固定 60s 周期

        def _run() -> None:
            db = SessionLocal()
            try:
                n = order_service.expire_pending_orders(db)
                if n:
                    logger.info("order-expiry: cancelled %d expired order(s)", n)
            except Exception as e:  # noqa: BLE001 - 后台任务需自吞
                logger.error("order-expiry task failed: %s", e)
            finally:
                db.close()

        await asyncio.to_thread(_run)


def probe_health() -> dict:
    """05 §7 健康自检探活：返回 db/redis 状态（供 30s 周期自检任务复用）。"""
    db_status = "ok"
    try:
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
        finally:
            db.close()
    except Exception:  # noqa: BLE001 - 探活需吞异常转状态
        db_status = "fail"
    redis_status = "ok"
    try:
        get_redis().ping()
    except Exception:  # noqa: BLE001
        redis_status = "fail"
    return {"db": db_status, "redis": redis_status}


def cleanup_expired_refresh_tokens(db: Session) -> int:
    """05 §7：删除已过期的 refresh_tokens 行（返回删除数，幂等）。"""
    n = db.execute(
        delete(RefreshToken).where(RefreshToken.expires_at < func.now())
    ).rowcount
    db.commit()
    return n or 0


async def _health_probe_loop() -> None:
    """05 §7：每 30s 探活 DB/Redis，任一失败打 error 日志（全 ok 不刷日志）。"""
    while True:
        await asyncio.sleep(30)
        try:
            st = await asyncio.to_thread(probe_health)
        except Exception as e:  # noqa: BLE001 - 后台任务需自吞
            logger.error("health-probe task failed: %s", e)
            continue
        if any(v != "ok" for v in st.values()):
            logger.error("health-probe: %s", st)


def _seconds_until_next_0300() -> float:
    """当前本地时间距下一个 03:00 的秒数（05 §7：每日 03:00 清理）。"""
    now = datetime.now()
    target = now.replace(hour=3, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def _token_cleanup_loop() -> None:
    """05 §7：每日 03:00 清理过期 refresh_tokens。幂等、单实例。

    DB 操作为同步，放到线程池避免阻塞事件循环；异常吞掉记日志（任务不能崩）。
    """
    while True:
        await asyncio.sleep(max(_seconds_until_next_0300(), 1.0))

        def _run() -> int:
            db = SessionLocal()
            try:
                return cleanup_expired_refresh_tokens(db)
            finally:
                db.close()

        try:
            n = await asyncio.to_thread(_run)
            if n:
                logger.info("token-cleanup: removed %d expired refresh token(s)", n)
        except Exception as e:  # noqa: BLE001
            logger.error("token-cleanup task failed: %s", e)


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    tasks = [
        asyncio.create_task(_order_expiry_loop()),
        asyncio.create_task(_health_probe_loop()),
        asyncio.create_task(_token_cleanup_loop()),
    ]
    logger.info(
        "background tasks started: order-expiry(60s) / health-probe(30s) / token-cleanup(daily 03:00)"
    )
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await t


def create_app() -> FastAPI:
    app = FastAPI(title="resource-mall", version="0.1.0", lifespan=_lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    @app.get("/health", tags=["infra"])
    def health() -> dict:
        """DB/Redis 双探活：任一失败 → 503 degraded（08 §7）。"""
        db_status, redis_status = "ok", "ok"
        try:
            db = SessionLocal()
            try:
                db.execute(text("SELECT 1"))
            finally:
                db.close()
        except Exception as e:  # noqa: BLE001 - 探活需吞异常转状态
            logger.warning("health: db probe failed: %s", e)
            db_status = "fail"
        try:
            get_redis().ping()
        except Exception as e:  # noqa: BLE001
            logger.warning("health: redis probe failed: %s", e)
            redis_status = "fail"

        ok = db_status == "ok" and redis_status == "ok"
        body = {"status": "ok" if ok else "degraded", "db": db_status, "redis": redis_status}
        if not ok:
            return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=body)
        return body

    return app


app = create_app()
