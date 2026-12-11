import secrets
from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .security import digest
from .store import scope


class Fault(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code


async def session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.factory() as db, db.begin():
        yield db


DB = Annotated[AsyncSession, Depends(session, scope="function")]


SessionCookie = Annotated[
    str | None,
    Depends(APIKeyCookie(name="axi_session", scheme_name="SessionCookie", auto_error=False)),
]
CSRF_DOC: dict[str, Any] = {
    "parameters": [
        {
            "in": "header",
            "name": "X-CSRF-Token",
            "required": True,
            "description": "Proof returned by login for this session.",
            "schema": {"type": "string"},
        }
    ]
}


async def principal(request: Request, db: DB, token: SessionCookie) -> UUID:
    if token is None or len(token) != 43:
        raise Fault(401, "authentication_required")
    row = (
        await db.execute(
            text("""
        SELECT user_id,csrf_hash FROM sessions WHERE token_hash=:token AND expires_at>now()
    """),
            {"token": digest(token)},
        )
    ).one_or_none()
    if row is None:
        raise Fault(401, "authentication_required")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        proof = digest(request.headers.get("X-CSRF-Token", ""))
        if not secrets.compare_digest(row.csrf_hash, proof):
            raise Fault(403, "csrf_required")
    return UUID(str(row.user_id))


User = Annotated[UUID, Depends(principal)]


async def membership(tenant_id: UUID, db: DB, user: User) -> str:
    role = (
        await db.execute(
            text("SELECT role FROM memberships WHERE tenant_id=:t AND user_id=:u"),
            {"t": tenant_id, "u": user},
        )
    ).scalar_one_or_none()
    if role is None:
        raise Fault(404, "tenant_not_found")
    await scope(db, tenant_id)
    return str(role)


Member = Annotated[str, Depends(membership)]
