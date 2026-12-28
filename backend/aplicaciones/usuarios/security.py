from datetime import datetime, timedelta, timezone as datetime_timezone
from math import ceil
from uuid import UUID

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.settings import api_settings as drf_settings
from rest_framework.throttling import BaseThrottle, SimpleRateThrottle
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.utils import get_md5_hash_password

from .models import AuthRateWindow, SesionAuth, Usuario


def token_session_id(token):
    try:
        return UUID(str(token["sid"]))
    except (KeyError, ValueError, TypeError):
        raise AuthenticationFailed("La sesión no es válida.")


def new_session(user, refresh):
    session = SesionAuth.objects.create(
        usuario=user,
        refresh_jti=refresh[api_settings.JTI_CLAIM],
        expires_at=datetime.fromtimestamp(refresh["exp"], tz=datetime_timezone.utc),
    )
    refresh["sid"] = str(session.pk)
    return refresh


class SessionJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not SesionAuth.objects.filter(
            pk=token_session_id(validated_token), usuario=user,
            revoked_at__isnull=True, expires_at__gt=timezone.now(),
        ).exists():
            raise AuthenticationFailed("La sesión no es válida.")
        return user


@transaction.atomic
def rotate_refresh(raw_token):
    refresh = RefreshToken(raw_token)
    sid = token_session_id(refresh)
    user_id = refresh.get(api_settings.USER_ID_CLAIM)
    session = SesionAuth.objects.select_for_update().filter(pk=sid, usuario_id=user_id).first()
    if not session or session.revoked_at or session.expires_at <= timezone.now():
        raise AuthenticationFailed("La sesión no es válida.")
    # Bloquear la sesión antes de comparar el JTI impide reutilización concurrente.
    user = Usuario.objects.filter(pk=user_id, is_active=True).first()
    if (
        not user
        or not constant_time_compare(session.refresh_jti, refresh[api_settings.JTI_CLAIM])
        or not constant_time_compare(
            str(refresh.get(api_settings.REVOKE_TOKEN_CLAIM, "")),
            get_md5_hash_password(user.password),
        )
    ):
        raise AuthenticationFailed("La sesión no es válida.")
    refresh.set_jti()
    refresh.set_iat()
    # Se conserva exp: siete días absolutos desde el login, no una sesión infinita.
    session.refresh_jti = refresh[api_settings.JTI_CLAIM]
    session.save(update_fields=["refresh_jti"])
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def revoke_refresh(raw_token):
    from rest_framework_simplejwt.exceptions import TokenError

    try:
        token = RefreshToken(raw_token)
        sid = token_session_id(token)
    except (TokenError, AuthenticationFailed):
        return
    # Un refresh anterior firmado de esta misma sesión también permite cerrar
    # esa familia durante una rotación concurrente, no la de otra sesión.
    SesionAuth.objects.filter(
        pk=sid, usuario_id=token.get(api_settings.USER_ID_CLAIM), revoked_at__isnull=True,
    ).update(revoked_at=timezone.now())


class DatabaseAuthThrottle(BaseThrottle):
    """Ventana fija compartida por todos los workers y serializada en PostgreSQL."""
    def allow_request(self, request, view):
        scope = view.throttle_scope
        rate = drf_settings.DEFAULT_THROTTLE_RATES[scope]
        limit, seconds = SimpleRateThrottle.parse_rate(self, rate)
        now = timezone.now()
        key = salted_hmac("aura-auth-rate", f"{scope}:{self.get_ident(request)}", algorithm="sha256").hexdigest()
        with transaction.atomic():
            AuthRateWindow.objects.get_or_create(
                key=key, defaults={"expires_at": now + timedelta(seconds=seconds)},
            )
            bucket = AuthRateWindow.objects.select_for_update().get(pk=key)
            now = timezone.now()
            if bucket.expires_at <= now:
                bucket.count = 0
                bucket.expires_at = now + timedelta(seconds=seconds)
            if bucket.count >= limit:
                self.retry_after = max(1, ceil((bucket.expires_at - now).total_seconds()))
                return False
            bucket.count += 1
            bucket.save(update_fields=["count", "expires_at"])
        return True

    def wait(self):
        return self.retry_after
