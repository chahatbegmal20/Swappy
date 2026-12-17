from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from apps.api.core.config import settings

bearer_scheme = HTTPBearer()
# A signed-in studio closes after this long with no activity ping.
IDLE_TIMEOUT = timedelta(hours=1)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRATION_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


async def open_session(user) -> None:
    """Start the 1-hour inactivity clock at sign-in."""
    now = datetime.now(timezone.utc)
    user.last_active_at = now
    user.updated_at = now
    await user.save()


async def touch_session(user) -> None:
    """Move the inactivity clock. Call only from a real activity ping."""
    now = datetime.now(timezone.utc)
    user.last_active_at = now
    user.updated_at = now
    await user.save()


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    payload = decode_access_token(credentials.credentials)
    user_id = payload.get("sub")
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")

    from apps.api.models.database import User

    user = await User.get(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    now = datetime.now(timezone.utc)
    last = _aware(getattr(user, "last_active_at", None))
    if last is None:
        iat = payload.get("iat")
        if isinstance(iat, (int, float)):
            last = datetime.fromtimestamp(iat, tz=timezone.utc)
    if last is not None and now - last > IDLE_TIMEOUT:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session ended after 1 hour of inactivity. Sign in again.",
        )
    return user
