from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from handoff.api.deps import get_db_session
from handoff.api.schemas import (
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    TokenPairResponse,
)
from handoff.core.security import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from handoff.db.models import AuditAction, AuditLog, Membership, Organization, TenantRole, User

router = APIRouter(prefix="/auth", tags=["auth"])


def _tokens(user_id: object) -> TokenPairResponse:
    subject = str(user_id)
    return TokenPairResponse(
        access_token=create_access_token(subject),
        refresh_token=create_refresh_token(subject),
    )


@router.post("/register", response_model=TokenPairResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest, session: AsyncSession = Depends(get_db_session)
) -> TokenPairResponse:
    existing = await session.execute(select(User).where(User.email == payload.email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User already exists.")

    user = User(
        email=str(payload.email),
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    organization = Organization(
        name=payload.full_name or payload.email.split("@")[0],
        slug=f"personal-{uuid4().hex[:12]}",
    )
    session.add(user)
    session.add(organization)
    await session.flush()
    session.add(Membership(tenant_id=organization.id, user_id=user.id, role=TenantRole.owner))
    session.add(
        AuditLog(
            tenant_id=organization.id,
            actor_user_id=user.id,
            action=AuditAction.registration,
            entity_type="organization",
            entity_id=str(organization.id),
            event_data={"email": str(payload.email)},
        )
    )
    await session.commit()
    return _tokens(user.id)


async def _login(session: AsyncSession, email: str, password: str) -> TokenPairResponse:
    result = await session.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password."
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is inactive.")

    membership = await session.execute(
        select(Membership)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at.asc())
    )
    first = membership.scalars().first()
    if first is not None:
        session.add(
            AuditLog(
                tenant_id=first.tenant_id,
                actor_user_id=user.id,
                action=AuditAction.login,
                entity_type="user",
                entity_id=str(user.id),
                event_data={"event": "user_logged_in"},
            )
        )
        await session.commit()
    return _tokens(user.id)


@router.post("/login", response_model=TokenPairResponse)
async def login(
    payload: LoginRequest, session: AsyncSession = Depends(get_db_session)
) -> TokenPairResponse:
    return await _login(session, str(payload.email), payload.password)


# OAuth2's password flow posts a form, which is what the Authorize button in /docs sends;
# /login keeps its JSON body for every other client.
@router.post("/token", response_model=TokenPairResponse, summary="Login (form, for /docs)")
async def token(
    form: OAuth2PasswordRequestForm = Depends(),
    session: AsyncSession = Depends(get_db_session),
) -> TokenPairResponse:
    return await _login(session, form.username, form.password)


@router.post("/refresh-token", response_model=TokenPairResponse)
async def refresh_token(payload: RefreshTokenRequest) -> TokenPairResponse:
    try:
        subject = decode_token(payload.refresh_token, "refresh")
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token."
        ) from exc
    return _tokens(subject)
