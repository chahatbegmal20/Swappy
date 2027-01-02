import hashlib
import hmac
import logging
import secrets
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse

from apps.api.core.config import settings
from apps.api.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    open_session,
    touch_session,
    verify_password,
)
from apps.api.models.database import OAuthState, PhoneOtp, SocialAccount, User, utcnow
from apps.api.models.schemas import (
    PhoneLoginRequest,
    PhoneOtpResponse,
    PhoneVerifyRequest,
    SetPasswordRequest,
    SocialAccountResponse,
    SocialLoginRequest,
    TokenResponse,
    UserLogin,
    UserRegister,
    UserResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

OTP_TTL_SECONDS = 300
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 30
OAUTH_STATE_TTL = 600


# â”€â”€ OAuth provider config â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

_PLACEHOLDER_OAUTH_VALUES = {
    "",
    "your-id-from-developers.facebook.com",
    "your-id-from-developer.x.com",
    "your-secret",
}


def _is_oauth_credential_configured(value: Optional[str]) -> bool:
    if not value:
        return False
    normalized = value.strip().lower()
    return normalized not in _PLACEHOLDER_OAUTH_VALUES and not normalized.startswith("your-")


def _get_oauth_providers() -> dict[str, dict]:
    return {
        "google": {
            "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "userinfo_url": "https://www.googleapis.com/oauth2/v3/userinfo",
            "scopes": "openid email profile",
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
        },
        "tiktok": {
            "authorize_url": "https://www.tiktok.com/v2/auth/authorize/",
            "token_url": "https://open.tiktokapis.com/v2/oauth/token/",
            "userinfo_url": "https://open.tiktokapis.com/v2/user/info/",
            "scopes": "user.info.basic",
            "client_id": settings.TIKTOK_CLIENT_KEY,
            "client_secret": settings.TIKTOK_CLIENT_SECRET,
        },
    }


# â”€â”€ helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _get_request_base(request: Optional[Request], *, default_base: str, prefer_origin: bool = False) -> str:
    if request is not None:
        if prefer_origin:
            for header_name in ("origin", "referer"):
                header_value = request.headers.get(header_name)
                if header_value:
                    parsed = urllib.parse.urlparse(header_value)
                    if parsed.scheme and parsed.netloc:
                        return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")

        forwarded_proto = request.headers.get("x-forwarded-proto")
        forwarded_host = request.headers.get("x-forwarded-host")
        host = forwarded_host or request.headers.get("host")
        if host:
            proto = (forwarded_proto or "http").split(",")[0].strip()
            if host.startswith("http://") or host.startswith("https://"):
                return host.rstrip("/")
            return f"{proto}://{host}".rstrip("/")

    return (default_base or "http://localhost:8000").rstrip("/")


def _allowed_frontend_bases() -> set[str]:
    allowed = {(settings.FRONTEND_URL or "").strip().rstrip("/")}
    if settings.is_development:
        allowed.update(
            {
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:3001",
                "http://127.0.0.1:3001",
            }
        )
    for origin in (settings.CORS_ALLOW_ORIGINS or "").split(","):
        candidate = origin.strip().rstrip("/")
        if candidate:
            allowed.add(candidate)
    return {item for item in allowed if item.startswith("http://") or item.startswith("https://")}


def _get_frontend_base(request: Optional[Request] = None, redirect_base: Optional[str] = None) -> str:
    """Return the Next.js origin for post-OAuth browser redirects.

    Always use FRONTEND_URL (never the API request Host). An empty/relative base
    would make Location: /auth/callback resolve against :8000 and 404.
    A return_to origin is accepted only when it is one of the known frontends.
    """
    del request  # kept for call-site compatibility
    requested = (redirect_base or "").strip().rstrip("/")
    if requested in _allowed_frontend_bases():
        return requested
    base = (settings.FRONTEND_URL or "").strip().rstrip("/")
    if not base.startswith("http://") and not base.startswith("https://"):
        base = "http://localhost:3000"
    return base


def _get_backend_base(request: Optional[Request] = None) -> str:
    """Canonical API origin — never trust Host / X-Forwarded-* for OAuth."""
    del request
    base = (settings.BACKEND_URL or "").strip().rstrip("/")
    if not base.startswith("http://") and not base.startswith("https://"):
        base = "http://127.0.0.1:8000"
    return base


def _get_redirect_uri(provider: str, request: Optional[Request] = None) -> str:
    """Must match Google Cloud Console exactly (settings.BACKEND_URL)."""
    return f"{_get_backend_base(request).rstrip('/')}/api/v1/auth/social/{provider}/callback"


async def _save_oauth_state(state: str, data: dict) -> None:
    expires = datetime.now(timezone.utc) + timedelta(seconds=OAUTH_STATE_TTL)
    doc = OAuthState(
        id=state,
        provider=data["provider"],
        redirect_uri=data["redirect_uri"],
        frontend_base=data["frontend_base"],
        code_verifier=data.get("code_verifier"),
        expires_at=expires,
    )
    await doc.insert()


async def _pop_oauth_state(state: str) -> Optional[dict]:
    doc = await OAuthState.get(state)
    if doc is None:
        return None
    await doc.delete()
    expires = doc.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) > expires:
        return None
    out: dict = {
        "provider": doc.provider,
        "redirect_uri": doc.redirect_uri,
        "frontend_base": doc.frontend_base,
        "created_at": doc.created_at.timestamp()
        if hasattr(doc.created_at, "timestamp")
        else time.time(),
    }
    if doc.code_verifier:
        out["code_verifier"] = doc.code_verifier
    return out


async def _find_or_create_social_user(
    provider: str,
    provider_user_id: str,
    email: Optional[str],
    name: str,
    avatar: Optional[str],
    access_token: Optional[str] = None,
    refresh_token: Optional[str] = None,
    raw_data: Optional[dict] = None,
) -> User:
    existing_link = await SocialAccount.find_one(
        SocialAccount.provider == provider,
        SocialAccount.provider_user_id == provider_user_id,
    )

    if existing_link:
        user = await User.get(existing_link.user_id)
        existing_link.access_token = access_token
        existing_link.refresh_token = refresh_token
        existing_link.raw_data = raw_data
        await existing_link.save()
        return user

    user: Optional[User] = None
    if email:
        user = await User.find_one(User.email == email)

    if user is None:
        user = User(
            email=email,
            name=name,
            auth_provider=provider,
            avatar_url=avatar,
            agent_trial_started_at=utcnow(),
        )
        await user.insert()

    social = SocialAccount(
        user_id=user.id,
        provider=provider,
        provider_user_id=provider_user_id,
        provider_email=email,
        provider_name=name,
        provider_avatar=avatar,
        access_token=access_token,
        refresh_token=refresh_token,
        raw_data=raw_data,
    )
    await social.insert()

    return user


async def _exchange_code_for_profile(
    provider: str,
    code: str,
    state_data: dict,
    request: Optional[Request] = None,
) -> dict:
    """Exchange authorization code for tokens, then fetch user profile."""
    cfg = _get_oauth_providers()[provider]
    redirect_uri = state_data.get("redirect_uri") or _get_redirect_uri(provider, request=request)

    if provider == "tiktok":
        token_data: dict = {
            "client_key": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
    else:
        token_data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
        }

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            cfg["token_url"],
            data=token_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

    if resp.status_code != 200:
        logger.error("Token exchange failed for %s: %s %s", provider, resp.status_code, resp.text)
        raise HTTPException(status_code=401, detail=f"Token exchange failed with {provider}")

    tokens = resp.json()
    # TikTok can return HTTP 200 with an error body and no access token.
    if tokens.get("error") and not tokens.get("access_token"):
        logger.error("Token exchange failed for %s: %s", provider, tokens.get("error"))
        raise HTTPException(status_code=401, detail=f"Token exchange failed with {provider}")

    access_token = tokens.get("access_token")
    refresh_token = tokens.get("refresh_token")
    id_token = tokens.get("id_token")

    if provider == "google" and id_token:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                cfg["userinfo_url"],
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if resp.status_code != 200:
            raise HTTPException(status_code=401, detail="Failed to fetch Google profile")
        profile = resp.json()
        return {
            "provider_user_id": profile["sub"],
            "email": profile.get("email"),
            "name": profile.get("name", profile.get("email", "Google User")),
            "avatar": profile.get("picture"),
            "access_token": access_token,
            "refresh_token": refresh_token,
            "raw": profile,
        }

    if provider == "tiktok":
        profile: dict = {}
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                cfg["userinfo_url"],
                params={"fields": "open_id,union_id,avatar_url,display_name"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if resp.status_code == 200:
            body = resp.json()
            error = body.get("error") or {}
            if not error or error.get("code") in (None, "", "ok"):
                profile = (body.get("data") or {}).get("user") or {}
        provider_user_id = str(profile.get("open_id") or tokens.get("open_id") or "")
        if not provider_user_id:
            raise HTTPException(status_code=401, detail="Failed to fetch TikTok profile")
        return {
            "provider_user_id": provider_user_id,
            "email": None,
            "name": profile.get("display_name") or "TikTok User",
            "avatar": profile.get("avatar_url"),
            "access_token": access_token,
            "refresh_token": refresh_token,
            "raw": profile or {"open_id": provider_user_id},
        }

    raise HTTPException(status_code=400, detail=f"Unknown provider: {provider}")


# â”€â”€ email auth â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: UserRegister):
    existing = await User.find_one(User.email == body.email)
    if existing:
        # If the pre-existing account is a social one, give the user actionable guidance
        # instead of a generic conflict â€” otherwise they don't know how to get in.
        if existing.auth_provider != "email":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"This email is already linked to {existing.auth_provider.capitalize()}. "
                    f"Please sign in with {existing.auth_provider.capitalize()} instead."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered. Try signing in instead.",
        )

    user = User(
        email=body.email,
        name=body.name,
        hashed_password=hash_password(body.password),
        auth_provider="email",
        region=body.region,
        language=body.language,
        agent_trial_started_at=utcnow(),
    )
    await user.insert()

    await open_session(user)
    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(access_token=token, user=UserResponse.from_user(user))


@router.post("/session/touch")
async def session_touch(user: User = Depends(get_current_user)):
    """Refresh the 1-hour inactivity clock. Ordinary API reads do not."""
    await touch_session(user)
    return {"ok": True}


@router.post("/login", response_model=TokenResponse)
async def login(body: UserLogin):
    user = await User.find_one(User.email == body.email)

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No account found for that email.",
        )

    # Social-only account: it has never had a password. Tell the user *why*,
    # so they know to click the Google or TikTok button instead of guessing.
    if not user.hashed_password:
        provider = (user.auth_provider or "social").capitalize()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                f"This account uses {provider} sign-in. "
                f"Sign in with {provider}, or set a password from Settings after signing in."
            ),
        )

    if not verify_password(body.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password.",
        )

    await open_session(user)
    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(access_token=token, user=UserResponse.from_user(user))


# â”€â”€ OAuth2 authorization code flow â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@router.get("/social/{provider}/authorize")
async def social_authorize(
    provider: str,
    request: Request,
    return_to: Optional[str] = Query(None),
):
    """
    Step 1: Redirect the user's browser to the OAuth provider's consent screen.
    The frontend navigates here in the same tab (no popup).
    """
    cfg = _get_oauth_providers().get(provider)
    if not cfg:
        raise HTTPException(status_code=400, detail=f"Unknown provider: {provider}")

    if not (
        _is_oauth_credential_configured(cfg.get("client_id"))
        and _is_oauth_credential_configured(cfg.get("client_secret"))
    ):
        if provider == "tiktok":
            missing = "Set TIKTOK_CLIENT_KEY and TIKTOK_CLIENT_SECRET in your .env file."
        else:
            missing = (
                f"Set {provider.upper()}_CLIENT_ID and {provider.upper()}_CLIENT_SECRET in your .env file."
            )
        raise HTTPException(
            status_code=400,
            detail=f"{provider} OAuth is not configured. {missing}",
        )

    state = secrets.token_urlsafe(32)
    redirect_uri = _get_redirect_uri(provider, request=request)
    if provider == "tiktok" and not redirect_uri.startswith("https://"):
        return _frontend_oauth_error(
            "TikTok login needs an HTTPS callback. Set BACKEND_URL to the public HTTPS API address, then register that callback in TikTok."
        )

    state_data: dict = {
        "provider": provider,
        "created_at": time.time(),
        "redirect_uri": redirect_uri,
        "frontend_base": _get_frontend_base(redirect_base=return_to),
    }

    if provider == "tiktok":
        params: dict = {
            "client_key": cfg["client_id"],
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": cfg["scopes"],
            "state": state,
        }
    else:
        params = {
            "client_id": cfg["client_id"],
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": cfg["scopes"],
            "state": state,
        }

    if provider == "google":
        params["access_type"] = "offline"
        params["prompt"] = "consent"

    await _save_oauth_state(state, state_data)

    auth_url = f"{cfg['authorize_url']}?{urllib.parse.urlencode(params)}"
    return RedirectResponse(url=auth_url, status_code=302)


def _frontend_oauth_error(message: str, frontend_base: Optional[str] = None) -> RedirectResponse:
    base = (frontend_base or _get_frontend_base()).rstrip("/")
    if not base.startswith("http"):
        base = _get_frontend_base()
    return RedirectResponse(
        url=f"{base}/auth/callback?error={urllib.parse.quote(message)}",
        status_code=302,
    )


@router.get("/social/{provider}/callback")
async def social_callback(
    provider: str,
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    error_description: Optional[str] = Query(None),
    request: Request = None,
):
    """
    Step 2: Provider redirects here after user consents.
    Exchange the code for tokens, fetch profile, create/find user, issue Swappy JWT.
    Redirect back to frontend with token in URL fragment.
    """
    if error:
        return _frontend_oauth_error(error_description or error)

    if not state or not code:
        return _frontend_oauth_error("Sign-in was cancelled or the provider did not return a code.")

    state_data = await _pop_oauth_state(state)
    if not state_data:
        return _frontend_oauth_error("Invalid or expired sign-in. Close this tab and try again.")

    frontend_base = state_data.get("frontend_base") or _get_frontend_base()
    if state_data.get("provider") and state_data["provider"] != provider:
        return _frontend_oauth_error("OAuth provider mismatch.", frontend_base)

    try:
        profile = await _exchange_code_for_profile(provider, code, state_data, request=request)
        user = await _find_or_create_social_user(
            provider=provider,
            provider_user_id=profile["provider_user_id"],
            email=profile.get("email"),
            name=profile["name"],
            avatar=profile.get("avatar"),
            access_token=profile.get("access_token"),
            refresh_token=profile.get("refresh_token"),
            raw_data=profile.get("raw"),
        )
        await open_session(user)
        jwt_token = create_access_token({"sub": str(user.id)})
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) else "Sign-in failed."
        if detail.startswith("Token exchange failed"):
            detail = "The sign-in provider rejected this login. Try again, and if it keeps failing check the provider secret on the API."
        return _frontend_oauth_error(detail, frontend_base)
    except Exception:
        logger.exception("OAuth %s callback failed", provider)
        return _frontend_oauth_error("Sign-in failed. Close this tab and try again.", frontend_base)

    callback_base = frontend_base
    if not str(callback_base).startswith("http"):
        callback_base = _get_frontend_base()
    redirect_url = (
        f"{str(callback_base).rstrip('/')}/auth/callback"
        f"?token={urllib.parse.quote(jwt_token)}"
        f"&provider={urllib.parse.quote(provider)}"
    )
    logger.info("OAuth %s success — redirecting browser to %s", provider, redirect_url.split("?")[0])
    return RedirectResponse(url=redirect_url, status_code=302)


@router.post("/social", response_model=TokenResponse)
async def social_login_direct(body: SocialLoginRequest):
    """
    Direct token exchange (for Google ID tokens from GIS popup, etc.).
    The frontend passes a provider token directly; we verify it.
    """
    verifier = _DIRECT_VERIFIERS.get(body.provider)
    if not verifier:
        raise HTTPException(
            status_code=400,
            detail=f"Direct token login not supported for '{body.provider}'. Use the /authorize flow instead.",
        )

    profile = await verifier(body.token)

    user = await _find_or_create_social_user(
        provider=body.provider,
        provider_user_id=profile["provider_user_id"],
        email=profile.get("email"),
        name=profile["name"],
        avatar=profile.get("avatar"),
        raw_data=profile.get("raw"),
    )

    await open_session(user)
    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(access_token=token, user=UserResponse.from_user(user))


async def _verify_google_id_token(token: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": token},
        )
    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid Google token")
    data = resp.json()
    return {
        "provider_user_id": data["sub"],
        "email": data.get("email"),
        "name": data.get("name", data.get("email", "Google User")),
        "avatar": data.get("picture"),
        "raw": data,
    }


_DIRECT_VERIFIERS = {
    "google": _verify_google_id_token,
}


@router.get("/social/providers")
async def list_providers():
    """Return which OAuth providers are configured and available."""
    available = {}
    for name, cfg in _get_oauth_providers().items():
        available[name] = {
            "configured": _is_oauth_credential_configured(cfg.get("client_id"))
            and _is_oauth_credential_configured(cfg.get("client_secret")),
            "authorize_url": f"/api/v1/auth/social/{name}/authorize",
            # Exact URI to paste into the provider console for this environment
            "redirect_uri": (
                f"{settings.BACKEND_URL.rstrip('/')}"
                f"/api/v1/auth/social/{name}/callback"
            ),
        }
    return {
        "env": settings.APP_ENV,
        "frontend_url": settings.FRONTEND_URL,
        "backend_url": settings.BACKEND_URL,
        "providers": available,
    }


@router.get("/social/accounts", response_model=list[SocialAccountResponse])
async def list_social_accounts(
    current_user: User = Depends(get_current_user),
):
    accounts = await SocialAccount.find(SocialAccount.user_id == current_user.id).to_list()
    return [SocialAccountResponse.model_validate(sa) for sa in accounts]


# â”€â”€ phone auth (OTP) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _normalize_phone(raw: str) -> str:
    text = (raw or "").strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) < 8 or len(digits) > 15:
        raise HTTPException(
            status_code=400,
            detail="Enter a valid phone number, including the country code.",
        )
    return f"+{digits}" if text.startswith("+") or len(digits) > 10 else digits


def _otp_hash(phone: str, code: str) -> str:
    return hmac.new(
        settings.JWT_SECRET.encode("utf-8"),
        f"{phone}:{code}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


@router.post("/phone/send-otp", response_model=PhoneOtpResponse, status_code=200)
async def phone_send_otp(body: PhoneLoginRequest):
    phone = _normalize_phone(body.phone)
    now = utcnow()
    existing = await PhoneOtp.get(phone)
    if existing and (now - _aware(existing.last_sent_at)).total_seconds() < OTP_RESEND_SECONDS:
        wait_for = OTP_RESEND_SECONDS - int((now - _aware(existing.last_sent_at)).total_seconds())
        raise HTTPException(
            status_code=429,
            detail=f"Wait {max(wait_for, 1)} seconds before requesting another code.",
        )

    code = _generate_otp()
    record = PhoneOtp(
        id=phone,
        code_hash=_otp_hash(phone, code),
        expires_at=now + timedelta(seconds=OTP_TTL_SECONDS),
        attempts=0,
        last_sent_at=now,
    )
    if existing:
        existing.code_hash = record.code_hash
        existing.expires_at = record.expires_at
        existing.attempts = 0
        existing.last_sent_at = now
        await existing.save()
    else:
        await record.insert()

    # No SMS provider is wired yet, so the code is returned for on-screen sign-in.
    logger.info("OTP created for %s (value not logged)", phone)
    return PhoneOtpResponse(
        message="One-time code created. Enter it to sign in.",
        expires_in_seconds=OTP_TTL_SECONDS,
        phone=phone,
        delivery="onscreen",
        otp=code,
        dev_otp=code,
    )


@router.post("/phone/verify", response_model=TokenResponse)
async def phone_verify(body: PhoneVerifyRequest):
    phone = _normalize_phone(body.phone)
    entry = await PhoneOtp.get(phone)
    if not entry:
        raise HTTPException(status_code=400, detail="No OTP requested for this number. Send OTP first.")

    if utcnow() > _aware(entry.expires_at):
        await entry.delete()
        raise HTTPException(status_code=400, detail="OTP expired. Request a new one.")

    entry.attempts += 1
    if entry.attempts > OTP_MAX_ATTEMPTS:
        await entry.delete()
        raise HTTPException(status_code=429, detail="Too many attempts. Request a new OTP.")

    if not hmac.compare_digest(entry.code_hash, _otp_hash(phone, body.code.strip())):
        await entry.save()
        left = max(OTP_MAX_ATTEMPTS - entry.attempts, 0)
        raise HTTPException(status_code=401, detail=f"Invalid OTP. {left} attempts left.")

    await entry.delete()

    user = await User.find_one(User.phone == phone)
    if user is None and phone.startswith("+"):
        user = await User.find_one(User.phone == phone[1:])
    if user is None:
        user = await User.find_one(User.phone == body.phone.strip())

    if user is None:
        user = User(
            phone=phone,
            name=f"User {phone[-4:]}",
            auth_provider="phone",
            agent_trial_started_at=utcnow(),
        )
        await user.insert()
    elif user.phone != phone:
        user.phone = phone
        await user.save()

    await open_session(user)
    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(access_token=token, user=UserResponse.from_user(user))


# â”€â”€ profile â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return UserResponse.from_user(current_user)


@router.put("/me", response_model=UserResponse)
async def update_me(
    updates: dict,
    current_user: User = Depends(get_current_user),
):
    allowed_fields = {"name", "region", "language", "avatar_url", "phone", "email"}
    for key, value in updates.items():
        if key in allowed_fields:
            setattr(current_user, key, value)
    current_user.updated_at = utcnow()
    await current_user.save()
    return UserResponse.from_user(current_user)


@router.post("/set-password", status_code=status.HTTP_204_NO_CONTENT)
async def set_password(
    body: SetPasswordRequest,
    current_user: User = Depends(get_current_user),
):
    """Attach or rotate the email/password login credential on the current account.

    Use cases:
    - A user who originally signed in with Google (or another social provider) wants to
      *also* be able to sign in with email + password. They call this while authenticated
      via their social session, and after this call, `/auth/login` starts working for them.
    - An existing email/password user wants to change their password â€” they must supply
      `current_password` for that.

    The user must have an email on their account for password login to be usable afterwards.
    """
    if not current_user.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Set an email on your account first â€” password login requires an email.",
        )

    # Rotation path: existing password must be verified.
    if current_user.hashed_password:
        if not body.current_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide your current password to change it.",
            )
        if not verify_password(body.current_password, current_user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Current password is incorrect.",
            )

    current_user.hashed_password = hash_password(body.new_password)
    current_user.updated_at = utcnow()
    await current_user.save()
    return None

