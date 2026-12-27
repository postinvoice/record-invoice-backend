"""Redis-backed user, token, and identifier rate-limiting throttles for DRF."""

import hashlib
import logging
import time

from django.core.cache import cache as default_cache
from rest_framework.throttling import SimpleRateThrottle

logger = logging.getLogger(__name__)


def _hash_value(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def _extract_auth_token(request) -> str | None:
    """Return a short hash of the presented Bearer / Token header if any."""
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    if not auth_header:
        return None
    parts = auth_header.strip().split(None, 1)
    token = parts[1].strip() if len(parts) == 2 else parts[0].strip()
    if not token:
        return None
    return _hash_value(token)


def _extract_target_identifier(request) -> str | None:
    """Extract normalized email / username / phone from request body for dual-key throttling."""
    try:
        data = request.data
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(data, dict):
        return None
    for field in ("email", "username", "email_or_username", "phone"):
        val = data.get(field)
        if isinstance(val, str) and val.strip():
            return _hash_value(val.strip().lower())
    return None


class RedisBaseThrottle(SimpleRateThrottle):
    """DRF throttle backed by Django's default (Redis) cache with safe fallback.

    Keys authenticated requests by ``user:<id>`` (preventing bypass via token
    rotation) and token-bearing unauthenticated requests by hashed token, or
    client IP otherwise.
    """

    cache = default_cache

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = f"user:{request.user.pk}"
        else:
            token_hash = _extract_auth_token(request)
            if token_hash:
                ident = f"tok:{token_hash}"
            else:
                ident = f"ip:{self.get_ident(request)}"
        return self.cache_format % {"scope": self.scope, "ident": ident}

    def allow_request(self, request, view):
        try:
            return super().allow_request(request, view)
        except Exception as exc:  # noqa: BLE001
            # Never crash API traffic if Redis is briefly restarting; log clearly.
            logger.warning("Rate-limit cache unavailable for scope=%s: %s", self.scope, exc)
            return True


class DualIdentifierRedisThrottle(RedisBaseThrottle):
    """Rate-limit by BOTH user/token/IP AND target account identifier (email/username).

    Prevents both:
    - A single IP/user spraying across many accounts
    - Distributed attackers brute-forcing a single account's password or 4-digit OTP
    """

    def allow_request(self, request, view):
        if self.rate is None:
            return True

        primary_key = self.get_cache_key(request, view)
        target_hash = _extract_target_identifier(request)
        keys = [primary_key]
        if target_hash:
            target_key = self.cache_format % {
                "scope": self.scope,
                "ident": f"target:{target_hash}",
            }
            if target_key != primary_key:
                keys.append(target_key)

        self.now = time.time()
        try:
            histories = {}
            for key in keys:
                history = list(self.cache.get(key, []))
                while history and history[-1] <= self.now - self.duration:
                    history.pop()
                if len(history) >= self.num_requests:
                    self.history = history
                    return self.throttle_failure()
                histories[key] = history

            for key, history in histories.items():
                history.insert(0, self.now)
                self.cache.set(key, history, self.duration)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Rate-limit cache unavailable for scope=%s: %s", self.scope, exc)
            return True


class DefaultUserTokenThrottle(RedisBaseThrottle):
    scope = "user"


class AiBillScanThrottle(RedisBaseThrottle):
    scope = "ai_bill_scan"


class DefaultAnonThrottle(RedisBaseThrottle):
    scope = "anon"

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            return None
        return super().get_cache_key(request, view)


class LoginRateThrottle(DualIdentifierRedisThrottle):
    """Strict rate limit on login attempts (per IP + per username/email)."""

    scope = "login"


class VerifyOtpRateThrottle(DualIdentifierRedisThrottle):
    """Strict rate limit on OTP verification to stop 4-digit OTP brute-forcing."""

    scope = "verify_otp"


class SendOtpRateThrottle(DualIdentifierRedisThrottle):
    """Limit OTP email/SMS dispatch to prevent inbox flooding."""

    scope = "send_otp"


class PasswordResetRateThrottle(DualIdentifierRedisThrottle):
    """Limit password reset, change, and forgot-username endpoints."""

    scope = "password_reset"


class RegisterRateThrottle(DualIdentifierRedisThrottle):
    """Limit new account registrations."""

    scope = "register"


class TokenRefreshRateThrottle(RedisBaseThrottle):
    """Limit JWT refresh token calls per user/token/IP."""

    scope = "token_refresh"


class InviteRateThrottle(RedisBaseThrottle):
    """Limit organization / friend invitation emails per user."""

    scope = "invite"
