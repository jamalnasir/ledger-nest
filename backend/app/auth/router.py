import uuid
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import RequestInfoDep, record_audit
from app.auth import links
from app.auth.deps import CurrentUser
from app.auth.models import RefreshToken, User
from app.auth.rate_limits import (
    check_email_link_allowed,
    check_login_allowed,
    check_register_allowed,
    record_login_failure,
    record_login_success,
)
from app.auth.schemas import (
    DemoAccountOut,
    EmailIn,
    LoginIn,
    MeOut,
    MessageOut,
    PasswordResetIn,
    RegisterIn,
    TokenIn,
    TokenOut,
    UserOut,
)
from app.auth.security import hash_password, verify_password
from app.auth.tokens import create_access_token, hash_refresh_token, new_refresh_token
from app.core.config import get_settings
from app.core.db import SessionDep, utcnow
from app.core.rate_limit import RateLimiterDep
from app.demo import DEMO_ACCOUNTS, DEMO_PASSWORD
from app.tenancy import invitations
from app.tenancy.service import create_organisation, list_organisations

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "ln_refresh"
# The cookie is only ever sent to the auth endpoints.
COOKIE_PATH = "/api/auth"
# Two tabs may refresh at the same moment with the same token. A token revoked this
# recently is still accepted once more instead of being treated as stolen.
REUSE_GRACE = timedelta(seconds=10)

# Verified against when the email is unknown, so both cases take the same time.
_DUMMY_HASH = hash_password(uuid.uuid4().hex)

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        raw_token,
        max_age=settings.refresh_token_days * 24 * 3600,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        REFRESH_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def _start_session(
    session: Session, user: User, response: Response, family_id: str | None = None
) -> TokenOut:
    """Issues a refresh token (as a cookie) and an access token for `user`."""
    raw_token, token_hash = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or str(uuid.uuid4()),
            token_hash=token_hash,
            expires_at=utcnow() + timedelta(days=get_settings().refresh_token_days),
        )
    )
    _set_refresh_cookie(response, raw_token)
    access_token, expires_in = create_access_token(user.id)
    return TokenOut(
        access_token=access_token, expires_in=expires_in, user=UserOut.model_validate(user)
    )


def _revoke_family(session: Session, family_id: str) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def _rotated_moments_ago(session: Session, token: RefreshToken, now: datetime) -> bool:
    """True if `token` was replaced by rotation within the grace period.

    The family must still have a live token: after a sign-out or a detected theft the
    whole family is revoked, and then no grace applies.
    """
    if token.revoked_at is None or now - token.revoked_at > REUSE_GRACE:
        return False
    live = session.scalar(
        select(func.count(RefreshToken.id)).where(
            RefreshToken.family_id == token.family_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        )
    )
    return bool(live)


def _session_ended(detail: str) -> JSONResponse:
    response = JSONResponse({"detail": detail}, status_code=status.HTTP_401_UNAUTHORIZED)
    _clear_refresh_cookie(response)
    return response


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterIn,
    response: Response,
    session: SessionDep,
    info: RequestInfoDep,
    limiter: RateLimiterDep,
) -> TokenOut:
    """Creates a user and signs them in.

    The user gets a first organisation of their own, or, with an invitation token, joins
    the organisation they were invited to.
    """
    check_register_allowed(limiter, info.ip_address)
    email = body.email.lower()
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")

    user = User(email=email, password_hash=hash_password(body.password), full_name=body.full_name)
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:  # two sign-ups with the same email at the same moment
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists"
        ) from exc

    record_audit(
        session,
        "auth.registered",
        info=info,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
    )
    confirmation = None
    if body.invitation_token is not None:
        # Fails if the invitation was sent to another address than the one signing up.
        invitations.accept(session, body.invitation_token, user, info)
    else:
        create_organisation(
            session, body.organisation_name or "", body.base_currency, owner=user, info=info
        )
        confirmation = links.verify_email(user, links.issue(session, user, links.VERIFY))
    tokens = _start_session(session, user, response)
    session.commit()
    if confirmation is not None:
        links.send_quietly(confirmation)
    return tokens


@router.post("/login", response_model=TokenOut)
def login(
    body: LoginIn,
    response: Response,
    session: SessionDep,
    info: RequestInfoDep,
    limiter: RateLimiterDep,
) -> TokenOut:
    email = body.email.lower()
    check_login_allowed(limiter, info.ip_address, email)

    user = session.scalar(select(User).where(User.email == email))
    password_ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)

    if user is None or not password_ok or not user.is_active:
        # Counted for unknown emails too, so the limit does not reveal which emails exist.
        record_login_failure(limiter, info.ip_address, email)
        if user is not None:
            record_audit(
                session,
                "auth.login_failed",
                info=info,
                actor_user_id=user.id,
                entity_type="user",
                entity_id=user.id,
            )
            session.commit()
        # One message for every failure, so the response does not reveal which emails exist.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")

    record_login_success(limiter, info.ip_address, email)
    record_audit(
        session,
        "auth.login",
        info=info,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
    )
    tokens = _start_session(session, user, response)
    session.commit()
    return tokens


@router.post("/refresh", response_model=TokenOut)
def refresh(
    response: Response,
    session: SessionDep,
    info: RequestInfoDep,
    refresh_token: RefreshCookie = None,
) -> TokenOut | JSONResponse:
    """Exchanges the refresh cookie for a new access token and a new refresh cookie."""
    if refresh_token is None:
        return _session_ended("Not signed in")

    stored = session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
        .with_for_update()
    )
    now = utcnow()
    if stored is None or stored.expires_at <= now:
        return _session_ended("Session expired")

    if stored.revoked_at is not None and not _rotated_moments_ago(session, stored, now):
        # A token that was already used is being used again: treat the family as stolen.
        _revoke_family(session, stored.family_id)
        record_audit(
            session,
            "auth.refresh_token_reuse",
            info=info,
            actor_user_id=stored.user_id,
            entity_type="user",
            entity_id=stored.user_id,
        )
        session.commit()
        return _session_ended("Session expired")

    user = session.get(User, stored.user_id)
    if user is None or not user.is_active:
        _revoke_family(session, stored.family_id)
        session.commit()
        return _session_ended("Session expired")

    if stored.revoked_at is None:
        stored.revoked_at = now
    tokens = _start_session(session, user, response, family_id=stored.family_id)
    session.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    session: SessionDep,
    info: RequestInfoDep,
    refresh_token: RefreshCookie = None,
) -> None:
    if refresh_token is not None:
        stored = session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
        )
        if stored is not None:
            _revoke_family(session, stored.family_id)
            record_audit(
                session,
                "auth.logout",
                info=info,
                actor_user_id=stored.user_id,
                entity_type="user",
                entity_id=stored.user_id,
            )
            session.commit()
    _clear_refresh_cookie(response)


# --- Links sent by email -------------------------------------------------------------

_LINK_INVALID = "This link is not valid any more. Ask for a new one."


@router.post(
    "/password-reset/request", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED
)
def request_password_reset(
    body: EmailIn, session: SessionDep, info: RequestInfoDep, limiter: RateLimiterDep
) -> MessageOut:
    """Emails a link to set a new password, if the address has an account.

    The answer is the same either way, so it does not show which addresses have accounts.
    """
    email = body.email.lower()
    check_email_link_allowed(limiter, info.ip_address, email)
    user = session.scalar(select(User).where(User.email == email, User.is_active))
    if user is not None:
        message = links.reset_email(user, links.issue(session, user, links.RESET))
        record_audit(
            session,
            "auth.password_reset_requested",
            info=info,
            actor_user_id=user.id,
            entity_type="user",
            entity_id=user.id,
        )
        session.commit()
        links.send_quietly(message)
    return MessageOut(detail="If that address has an account, a link is on its way.")


@router.post("/password-reset/confirm", response_model=MessageOut)
def reset_password(body: PasswordResetIn, session: SessionDep, info: RequestInfoDep) -> MessageOut:
    """Sets a new password from a reset link, and signs the account out everywhere."""
    user = links.consume(session, body.token, links.RESET)
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _LINK_INVALID)
    now = utcnow()
    user.password_hash = hash_password(body.password)
    # The link arrived by email, so the address is the user's.
    if user.email_verified_at is None:
        user.email_verified_at = now
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    record_audit(
        session,
        "auth.password_reset",
        info=info,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
    )
    session.commit()
    return MessageOut(detail="Your password is changed. Sign in with the new one.")


@router.post(
    "/verify-email/request", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED
)
def request_email_verification(
    user: CurrentUser, session: SessionDep, info: RequestInfoDep, limiter: RateLimiterDep
) -> MessageOut:
    """Sends the signed-in user a new link to confirm their email address."""
    if user.email_verified:
        return MessageOut(detail="Your email address is already confirmed.")
    check_email_link_allowed(limiter, info.ip_address, user.email)
    message = links.verify_email(user, links.issue(session, user, links.VERIFY))
    session.commit()
    links.send_quietly(message)
    return MessageOut(detail=f"A link is on its way to {user.email}.")


@router.post("/verify-email/confirm", response_model=MessageOut)
def verify_email(body: TokenIn, session: SessionDep, info: RequestInfoDep) -> MessageOut:
    """Confirms an email address from the link that was sent to it."""
    user = links.consume(session, body.token, links.VERIFY)
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _LINK_INVALID)
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()
    record_audit(
        session,
        "auth.email_verified",
        info=info,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
    )
    session.commit()
    return MessageOut(detail="Your email address is confirmed.")


@router.get("/demo-accounts", response_model=list[DemoAccountOut])
def demo_accounts() -> list[DemoAccountOut]:
    """The demo logins for the sign-in page. Empty unless DEMO_MODE is on."""
    if not get_settings().demo_mode:
        return []
    return [
        DemoAccountOut(role=role, full_name=full_name, email=email, password=DEMO_PASSWORD)
        for role, email, full_name in DEMO_ACCOUNTS
    ]


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser, session: SessionDep) -> MeOut:
    return MeOut(
        user=UserOut.model_validate(user), organisations=list_organisations(session, user.id)
    )
