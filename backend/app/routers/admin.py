"""Read-only admin API behind the /admin page: one admin account (ADMIN_USERNAME /
ADMIN_PASSWORD from the environment), usage numbers, and filtered views of the
database tables. Nothing here writes to the tables except the audit log."""
import secrets
import time
from datetime import date, timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy import Text, and_, cast, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.deps import client_ip
from app.models import AuditLog, EmailVerificationToken, Job, JobStatus, User
from app.rate_limit import clear_failed_logins, is_locked_out, register_failed_login
from app.security import decode_access_token, set_session_cookie

router = APIRouter(prefix="/admin", tags=["admin"])
settings = get_settings()

COOKIE = "admin_token"
TABLES = {
    "jobs": Job,
    "users": User,
    "audit_log": AuditLog,
    "email_verification_tokens": EmailVerificationToken,
}
# Never sent to the browser: secrets, and per-sample genetic results.
HIDDEN = {"password_hash", "token_hash", "predictions"}
MAX_ROWS = 200


class AdminLogin(BaseModel):
    username: str
    password: str


def require_admin(response: Response, admin_token: str | None = Cookie(default=None)) -> str:
    claims = decode_access_token(admin_token or "", kind="admin")
    if not claims or claims["sub"] != settings.admin_username:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Admin login required")
    # Same sliding session as researchers (see deps.get_current_user).
    if claims["exp"] - time.time() < settings.access_token_ttl_minutes * 30:
        set_session_cookie(response, claims["sub"], kind="admin", cookie=COOKIE)
    return claims["sub"]


@router.post("/login")
async def login(
    body: AdminLogin, response: Response, request_ip: str = Depends(client_ip), db: AsyncSession = Depends(get_db)
):
    if not settings.admin_password:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Admin access is not configured")
    key = f"admin:{body.username}"
    if await is_locked_out(key, request_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts. Try again later.")
    ok = secrets.compare_digest(body.username.encode(), settings.admin_username.encode()) & secrets.compare_digest(
        body.password.encode(), settings.admin_password.encode()
    )
    db.add(AuditLog(event="admin_login_success" if ok else "admin_login_failed", ip_address=request_ip, detail=body.username[:64]))
    await db.commit()
    if not ok:
        await register_failed_login(key, request_ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    await clear_failed_logins(key, request_ip)
    set_session_cookie(response, settings.admin_username, kind="admin", cookie=COOKIE)
    return {"username": settings.admin_username}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(COOKIE, path="/", domain=settings.cookie_domain)
    return {"ok": True}


@router.get("/me")
async def me(username: str = Depends(require_admin)):
    return {"username": username}


@router.get("/stats")
async def stats(days: int = 30, _: str = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    days = max(1, min(days, 365))
    by_status = dict((await db.execute(select(Job.status, func.count()).group_by(Job.status))).all())
    users_total, users_verified = (
        await db.execute(select(func.count(), func.count().filter(User.is_verified)).select_from(User))
    ).one()
    samples, avg_run = (
        await db.execute(
            select(
                func.coalesce(func.sum(Job.sample_count), 0),
                func.avg(func.extract("epoch", Job.completed_at - Job.started_at)),
            ).where(Job.status == JobStatus.done)
        )
    ).one()
    start = date.today() - timedelta(days=days - 1)
    day = func.date(Job.completed_at)
    per_day = {
        (d, s): n
        for d, s, n in (
            await db.execute(
                select(day, Job.status, func.count())
                .where(Job.completed_at.is_not(None), day >= start)
                .group_by(day, Job.status)
            )
        ).all()
    }
    return {
        "users": {"total": users_total, "verified": users_verified},
        "jobs": {s.value: by_status.get(s, 0) for s in JobStatus},
        "samples_inferred": int(samples),
        "avg_run_seconds": round(avg_run) if avg_run is not None else None,
        "per_day": [
            {
                "date": (start + timedelta(days=i)).isoformat(),
                "done": per_day.get((start + timedelta(days=i), JobStatus.done), 0),
                "failed": per_day.get((start + timedelta(days=i), JobStatus.failed), 0),
            }
            for i in range(days)
        ],
    }


def _columns(model) -> list:
    return [c for c in model.__table__.columns if c.name not in HIDDEN]


@router.get("/tables")
async def tables(_: str = Depends(require_admin)):
    return [{"name": n, "columns": [c.name for c in _columns(m)]} for n, m in TABLES.items()]


@router.get("/tables/{name}")
async def table_rows(
    name: str,
    request: Request,
    search: str = "",
    sort: str = "created_at",
    desc: bool = True,
    limit: int = 50,
    offset: int = 0,
    _: str = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Rows of one table. `search` matches any column; `f_<column>=text` matches
    that column (both case-insensitive substrings). Table, column and sort names
    come from the fixed lists above; filter values are bound parameters."""
    model = TABLES.get(name)
    if model is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown table")
    cols = {c.name: c for c in _columns(model)}
    if sort not in cols:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown sort column")
    conditions = []
    if search:
        conditions.append(or_(*(cast(c, Text).ilike(f"%{search}%") for c in cols.values())))
    for key, value in request.query_params.items():
        if key.startswith("f_") and value:
            col = cols.get(key[2:])
            if col is None:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown filter column {key[2:]!r}")
            conditions.append(cast(col, Text).ilike(f"%{value}%"))
    where = and_(*conditions) if conditions else true()
    total = (await db.execute(select(func.count()).select_from(model).where(where))).scalar_one()
    order = cols[sort].desc().nulls_last() if desc else cols[sort].asc().nulls_last()
    rows = (
        await db.execute(
            select(*cols.values()).where(where).order_by(order).limit(max(1, min(limit, MAX_ROWS))).offset(max(0, offset))
        )
    ).all()
    return {
        "columns": list(cols),
        "total": total,
        "rows": jsonable_encoder([dict(r._mapping) for r in rows]),
    }
