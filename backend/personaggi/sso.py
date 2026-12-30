import base64
import hashlib
import logging
import secrets
from urllib.parse import urljoin, urlparse, urlunparse

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import transaction
from django.http import HttpResponseRedirect
from django.utils.text import slugify
from rest_framework import permissions, status
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

from personaggi.arcana_oidc import (
    ArcanaOIDCError,
    authorization_redirect_url,
    email_is_verified,
    end_session_url,
    exchange_authorization_code,
    fetch_userinfo,
    issuer_url,
    merge_oidc_profile,
    probe_oidc_reachable,
    requested_scopes,
    verify_id_token,
)
from personaggi.campaigns import ensure_user_in_base_campaign
from personaggi.models import ArcanaSSOIdentity


STATE_CACHE_PREFIX = "arcana:sso:state:"
TICKET_CACHE_PREFIX = "arcana:sso:ticket:"
logger = logging.getLogger(__name__)


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return _base64url(digest)


def _client_registered_origin() -> str:
    """
    Origin della redirect_uri registrata su Arcana per questo client.
    Serve per costruire return_to / logout compatibili con la whitelist AD.
    """
    redirect_uri = str(getattr(settings, "ARCANA_SSO_REDIRECT_URI", "") or "").strip()
    if not redirect_uri:
        return ""
    parsed = urlparse(redirect_uri)
    if not parsed.scheme or not parsed.netloc:
        return ""
    return urlunparse((parsed.scheme, parsed.netloc, "", "", "", "")).rstrip("/")


def _frontend_login_url(request) -> str:
    configured = str(getattr(settings, "ARCANA_SSO_FRONTEND_LOGIN_PATH", "/login") or "/login").strip()
    if configured.startswith("http://") or configured.startswith("https://"):
        return configured
    if not configured.startswith("/"):
        configured = f"/{configured}"
    # Allinea host/scheme alla redirect_uri registrata su Arcana (evita http dietro proxy).
    client_origin = _client_registered_origin()
    if client_origin:
        return f"{client_origin}{configured}"
    return request.build_absolute_uri(configured)


def _arcana_ruoli_tokens(raw) -> list[str]:
    """
    Normalizza il campo ruoli del profilo AD legacy (stringa, lista JSON, ecc.)
    in token minuscoli per i controlli di conformità sui profili già salvati.
    """
    if raw is None:
        return []
    if isinstance(raw, (list, tuple, set)):
        return [str(x).strip().lower() for x in raw if str(x).strip()]
    s = str(raw).strip()
    if not s:
        return []
    if "," in s:
        return [p.strip().lower() for p in s.split(",") if p.strip()]
    return [s.lower()]


def _build_unique_username(raw: str) -> str:
    base = slugify(raw or "", allow_unicode=False).replace("-", ".").strip(".")
    if not base:
        base = f"arcana.user.{secrets.token_hex(3)}"
    candidate = base[:150]
    suffix = 1
    while User.objects.filter(username=candidate).exists():
        suffix_txt = f".{suffix}"
        candidate = f"{base[:150 - len(suffix_txt)]}{suffix_txt}"
        suffix += 1
    return candidate


def _profile_username_hint(profile: dict, email: str, sub: str) -> str:
    return (
        str(profile.get("preferred_username") or "").strip()
        or str(profile.get("username") or "").strip()
        or str(profile.get("name") or "").strip()
        or (email.split("@")[0] if email else "")
        or f"arcana-{sub}"
    )


def _profile_names(profile: dict) -> tuple[str, str]:
    first_name = str(profile.get("given_name") or profile.get("nome") or "").strip()
    last_name = str(profile.get("family_name") or profile.get("cognome") or "").strip()
    return first_name, last_name


def _upsert_local_user(profile: dict) -> User:
    sub = str(profile.get("sub") or profile.get("arcanadomine_id") or "").strip()
    if not sub:
        raise ValueError("Profilo OIDC senza sub")

    email = (profile.get("email") or "").strip().lower()
    username_hint = _profile_username_hint(profile, email, sub)
    first_name, last_name = _profile_names(profile)

    with transaction.atomic():
        identity = ArcanaSSOIdentity.objects.select_related("user").filter(provider_sub=sub).first()
        if identity:
            user = identity.user
        else:
            user = None
            if email:
                candidate = User.objects.filter(email__iexact=email).first()
                if candidate:
                    existing_identity = (
                        ArcanaSSOIdentity.objects.select_related("user")
                        .filter(user=candidate)
                        .first()
                    )
                    if existing_identity and existing_identity.provider_sub != sub:
                        # Migrazione dal vecchio SSO WordPress: il sub può cambiare,
                        # l'email verificata resta il collegamento stabile.
                        logger.warning(
                            "Arcana SSO: aggiorno provider_sub da %s a %s per user=%s",
                            existing_identity.provider_sub,
                            sub,
                            candidate.username,
                        )
                        existing_identity.provider_sub = sub
                        existing_identity.save(update_fields=["provider_sub", "updated_at"])
                        identity = existing_identity
                        user = candidate
                    elif existing_identity:
                        identity = existing_identity
                        user = candidate
                    else:
                        user = candidate
            if identity is None:
                if user is None:
                    user = User.objects.create(
                        username=_build_unique_username(username_hint),
                        email=email,
                        first_name=first_name,
                        last_name=last_name,
                        is_active=True,
                    )
                    user.set_unusable_password()
                    user.save(update_fields=["password"])

                identity = ArcanaSSOIdentity.objects.create(
                    user=user,
                    provider_sub=sub,
                    email_snapshot=email,
                    username_snapshot=username_hint,
                    ad_profile_json=profile or {},
                )

        dirty_fields = []
        if email and user.email != email:
            user.email = email
            dirty_fields.append("email")
        if first_name and user.first_name != first_name:
            user.first_name = first_name
            dirty_fields.append("first_name")
        if last_name and user.last_name != last_name:
            user.last_name = last_name
            dirty_fields.append("last_name")
        if not user.is_active:
            user.is_active = True
            dirty_fields.append("is_active")
        if dirty_fields:
            user.save(update_fields=dirty_fields)

        ArcanaSSOIdentity.objects.filter(pk=identity.pk).update(
            email_snapshot=email,
            username_snapshot=username_hint,
            ad_profile_json=profile or {},
        )

    # Safety net: garantisce membership base anche per utenti legacy creati in percorsi
    # che in passato potevano non attivare correttamente il signal post_save(User).
    ensure_user_in_base_campaign(user)
    return user


def _sso_config_or_error():
    issuer = issuer_url()
    client_id = str(getattr(settings, "ARCANA_SSO_CLIENT_ID", "") or "").strip()
    redirect_uri = str(getattr(settings, "ARCANA_SSO_REDIRECT_URI", "") or "").strip()
    if not (issuer and client_id and redirect_uri):
        return None
    return issuer, client_id, redirect_uri


class ArcanaSSOLoginStartView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        if not getattr(settings, "ARCANA_SSO_ENABLED", False):
            return Response({"error": "Arcana SSO non abilitato"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        config = _sso_config_or_error()
        if not config:
            return Response({"error": "Configurazione SSO incompleta"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        _issuer, client_id, redirect_uri = config

        next_path = (request.GET.get("next") or "/app").strip() or "/app"
        if not next_path.startswith("/"):
            next_path = "/app"

        verifier = _base64url(secrets.token_bytes(64))
        state = _base64url(secrets.token_bytes(24))
        nonce = _base64url(secrets.token_bytes(24))
        challenge = _pkce_challenge(verifier)

        cache.set(
            f"{STATE_CACHE_PREFIX}{state}",
            {"code_verifier": verifier, "nonce": nonce, "next_path": next_path},
            timeout=600,
        )

        auth_params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": requested_scopes(),
            # Forza la schermata di login Arcana per evitare riuso silenzioso
            # di una sessione già aperta con un altro account.
            "prompt": "login",
        }
        max_age = str(getattr(settings, "ARCANA_SSO_AUTHORIZE_MAX_AGE", "") or "").strip()
        if max_age:
            auth_params["max_age"] = max_age
        try:
            return HttpResponseRedirect(authorization_redirect_url(auth_params))
        except ArcanaOIDCError:
            logger.exception("Arcana SSO: discovery OIDC fallita in login")
            login_url = _frontend_login_url(request)
            return HttpResponseRedirect(f"{login_url}?arcana_error=discovery_failed")


class ArcanaSSOCallbackView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        login_url = _frontend_login_url(request)
        oauth_error = (request.GET.get("error") or "").strip()
        if oauth_error:
            logger.warning("Arcana SSO callback error=%s", oauth_error)
            return HttpResponseRedirect(f"{login_url}?arcana_error=callback_failed")

        code = (request.GET.get("code") or "").strip()
        state = (request.GET.get("state") or "").strip()
        if not code or not state:
            return HttpResponseRedirect(f"{login_url}?arcana_error=missing_code_or_state")

        expected_issuer = issuer_url()
        callback_iss = (request.GET.get("iss") or "").strip().rstrip("/")
        if callback_iss and expected_issuer and callback_iss != expected_issuer:
            return HttpResponseRedirect(f"{login_url}?arcana_error=invalid_issuer")

        state_key = f"{STATE_CACHE_PREFIX}{state}"
        state_data = cache.get(state_key)
        cache.delete(state_key)
        if not state_data:
            return HttpResponseRedirect(f"{login_url}?arcana_error=invalid_state")

        client_id = str(getattr(settings, "ARCANA_SSO_CLIENT_ID", "") or "").strip()
        client_secret = str(getattr(settings, "ARCANA_SSO_CLIENT_SECRET", "") or "").strip()
        redirect_uri = str(getattr(settings, "ARCANA_SSO_REDIRECT_URI", "") or "").strip()

        try:
            token_data = exchange_authorization_code(
                code=code,
                redirect_uri=redirect_uri,
                client_id=client_id,
                client_secret=client_secret,
                code_verifier=state_data["code_verifier"],
            )
            id_token = str(token_data.get("id_token") or "").strip()
            if not id_token:
                return HttpResponseRedirect(f"{login_url}?arcana_error=missing_id_token")

            id_claims = verify_id_token(
                id_token,
                nonce=str(state_data.get("nonce") or ""),
                client_id=client_id,
                issuer=expected_issuer,
            )
            access_token = str(token_data.get("access_token") or "").strip()
            userinfo = fetch_userinfo(access_token) if access_token else {}
            profile = merge_oidc_profile(id_claims, userinfo)
            if not email_is_verified(profile):
                return HttpResponseRedirect(f"{login_url}?arcana_error=email_not_verified")

            logger.info(
                "Arcana callback OIDC: sub=%s email=%s username=%s",
                profile.get("sub"),
                profile.get("email"),
                profile.get("preferred_username") or profile.get("username"),
            )
            user = _upsert_local_user(profile)
            logger.info(
                "Arcana callback mapped local user: username=%s email=%s id=%s",
                user.username,
                user.email,
                user.id,
            )
            local_token, _ = Token.objects.get_or_create(user=user)
        except ArcanaOIDCError:
            logger.exception("Arcana SSO callback OIDC failed")
            return HttpResponseRedirect(f"{login_url}?arcana_error=callback_failed")
        except Exception:
            logger.exception("Arcana SSO callback failed")
            return HttpResponseRedirect(f"{login_url}?arcana_error=callback_failed")

        ticket = _base64url(secrets.token_bytes(24))
        cache.set(
            f"{TICKET_CACHE_PREFIX}{ticket}",
            {
                "token": local_token.key,
                "is_staff": bool(user.is_staff),
                "is_superuser": bool(user.is_superuser),
                "next": state_data.get("next_path") or "/app",
            },
            timeout=90,
        )
        return HttpResponseRedirect(f"{login_url}?arcana_ticket={ticket}")


class ArcanaSSOExchangeTicketView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        ticket = str(request.data.get("ticket") or "").strip()
        if not ticket:
            return Response({"error": "ticket richiesto"}, status=status.HTTP_400_BAD_REQUEST)

        cache_key = f"{TICKET_CACHE_PREFIX}{ticket}"
        payload = cache.get(cache_key)
        cache.delete(cache_key)
        if not payload:
            return Response({"error": "ticket non valido o scaduto"}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload, status=status.HTTP_200_OK)


class ArcanaSSOPasswordStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        identity = ArcanaSSOIdentity.objects.filter(user=request.user).first()
        is_arcana_user = bool(identity)
        has_local_password = ArcanaSSOIdentity.objects.filter(
            user=request.user, local_password_configured=True
        ).exists()
        ad_status = self._compute_ad_status(identity)
        return Response(
            {
                "is_arcana_user": is_arcana_user,
                "has_local_password": has_local_password,
                "show_reminder": bool(is_arcana_user and not has_local_password),
                "ad_status": ad_status,
            },
            status=status.HTTP_200_OK,
        )

    @staticmethod
    def _compute_ad_status(identity):
        if not identity:
            return {
                "code": "not_logged",
                "label": "Non loggato con AD",
                "color": "red",
                "raw_ruoli": None,
                "membership": None,
            }

        profile = identity.ad_profile_json or {}
        membership = profile.get("membership")
        if isinstance(membership, dict):
            year = membership.get("year")
            if membership.get("valid") is True:
                label = "In regola con AD"
                if year:
                    label = f"In regola con AD ({year})"
                return {
                    "code": "compliant",
                    "label": label,
                    "color": "green",
                    "raw_ruoli": profile.get("Ruoli", profile.get("ruoli")),
                    "membership": membership,
                }
            return {
                "code": "not_compliant",
                "label": "Non in regola con AD",
                "color": "yellow",
                "raw_ruoli": profile.get("Ruoli", profile.get("ruoli")),
                "membership": membership,
            }

        raw_ruoli = profile.get("Ruoli", profile.get("ruoli"))
        tokens = _arcana_ruoli_tokens(raw_ruoli)
        # Profili legacy WordPress: solo "registrato" = non in regola.
        not_compliant = (not tokens) or all(t == "registrato" for t in tokens)
        if not_compliant:
            return {
                "code": "not_compliant",
                "label": "Non in regola con AD",
                "color": "yellow",
                "raw_ruoli": raw_ruoli,
                "membership": None,
            }

        return {
            "code": "compliant",
            "label": "In regola con AD",
            "color": "green",
            "raw_ruoli": raw_ruoli,
            "membership": None,
        }


class ArcanaSSOSetLocalPasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not ArcanaSSOIdentity.objects.filter(user=request.user).exists():
            return Response({"error": "Utente non associato ad Arcana SSO"}, status=status.HTTP_403_FORBIDDEN)

        new_password = str(request.data.get("new_password") or "").strip()
        confirm_password = str(request.data.get("confirm_password") or "").strip()
        if len(new_password) < 8:
            return Response({"error": "La password deve essere di almeno 8 caratteri."}, status=status.HTTP_400_BAD_REQUEST)
        if new_password != confirm_password:
            return Response({"error": "Le password non coincidono."}, status=status.HTTP_400_BAD_REQUEST)

        request.user.set_password(new_password)
        request.user.save(update_fields=["password"])
        ArcanaSSOIdentity.objects.filter(user=request.user).update(local_password_configured=True)
        return Response({"message": "Password locale impostata con successo."}, status=status.HTTP_200_OK)


def _hr_profile_fields(profile: dict) -> dict:
    membership = profile.get("membership") if isinstance(profile.get("membership"), dict) else None
    return {
        "sub": profile.get("sub"),
        "arcanadomine_id": profile.get("arcanadomine_id") or profile.get("sub"),
        "username": profile.get("preferred_username") or profile.get("username") or profile.get("name"),
        "nome": profile.get("given_name") or profile.get("nome"),
        "cognome": profile.get("family_name") or profile.get("cognome"),
        "email": profile.get("email"),
        "email_verified": profile.get("email_verified"),
        "membership": membership,
        "ruoli": profile.get("ruoli"),
        "tipologia": profile.get("tipologia"),
        "stato": profile.get("stato"),
    }


class ArcanaSSOStaffProfilesView(APIView):
    permission_classes = [IsAuthenticated, IsAdminUser]

    def get(self, request):
        identities = (
            ArcanaSSOIdentity.objects.select_related("user")
            .order_by("user__username", "-updated_at")
        )
        results = []
        for identity in identities:
            profile = identity.ad_profile_json or {}
            user = identity.user
            full_name = f"{user.first_name or ''} {user.last_name or ''}".strip()
            results.append(
                {
                    "id": str(identity.id),
                    "provider_sub": identity.provider_sub,
                    "created_at": identity.created_at,
                    "updated_at": identity.updated_at,
                    "email_snapshot": identity.email_snapshot,
                    "username_snapshot": identity.username_snapshot,
                    "user": {
                        "id": user.id,
                        "username": user.username,
                        "email": user.email,
                        "full_name": full_name or user.username,
                        "is_staff": bool(user.is_staff),
                        "is_superuser": bool(user.is_superuser),
                        "has_local_password": bool(identity.local_password_configured),
                    },
                    "arcana_profile_hr": _hr_profile_fields(profile),
                    "arcana_profile_json": profile,
                }
            )
        return Response(results, status=status.HTTP_200_OK)


class ArcanaSSOStatusView(APIView):
    """Stato SSO per la UI di login (abilitazione + raggiungibilità rete)."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        enabled = bool(getattr(settings, "ARCANA_SSO_ENABLED", False))
        reachable = probe_oidc_reachable() if enabled else False
        return Response({"enabled": enabled, "reachable": reachable}, status=status.HTTP_200_OK)


class ArcanaSSOFrontChannelLogoutView(APIView):
    """
    Logout federato OIDC su Arcana Domine:
    - chiude la sessione IdP nel browser
    - ritorna alla pagina richiesta (default login frontend KOR35)
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        client_id = str(getattr(settings, "ARCANA_SSO_CLIENT_ID", "") or "").strip()
        return_to_raw = (request.GET.get("return_to") or "/login").strip() or "/login"
        client_origin = _client_registered_origin()
        if return_to_raw.startswith("/"):
            if client_origin:
                return_to = urljoin(f"{client_origin}/", return_to_raw.lstrip("/"))
            else:
                return_to = request.build_absolute_uri(return_to_raw)
        else:
            return_to = return_to_raw
        if not client_id:
            return HttpResponseRedirect(return_to)
        logout_url = end_session_url(return_to=return_to, client_id=client_id)
        if not logout_url:
            return HttpResponseRedirect(return_to)
        return HttpResponseRedirect(logout_url)
