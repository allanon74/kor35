"""
Client OpenID Connect per Arcana Domine.

Discovery, scambio authorization code + PKCE, verifica id_token (JWKS)
e lettura userinfo. Gli endpoint non sono hardcoded: si leggono da
`{issuer}/.well-known/openid-configuration`.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

import requests
from django.conf import settings
from django.core.cache import cache
from jwcrypto import jwk, jwt as jwcrypto_jwt

logger = logging.getLogger(__name__)

DISCOVERY_CACHE_PREFIX = "arcana:oidc:discovery:"
JWKS_CACHE_PREFIX = "arcana:oidc:jwks:"
DISCOVERY_TTL = 3600
JWKS_TTL = 3600
HTTP_TIMEOUT = 12
JWT_LEEWAY_SECONDS = 60
ALLOWED_ID_TOKEN_ALGS = ("EdDSA",)

DEFAULT_SCOPES = "openid profile email offline_access membership real_name"


class ArcanaOIDCError(Exception):
    """Errore di protocollo o di verifica OIDC."""


def issuer_url() -> str:
    return str(getattr(settings, "ARCANA_SSO_BASE_URL", "") or "").strip().rstrip("/")


def requested_scopes() -> str:
    configured = str(getattr(settings, "ARCANA_SSO_SCOPES", "") or "").strip()
    return configured or DEFAULT_SCOPES


def discovery_url(issuer: str | None = None) -> str:
    base = (issuer or issuer_url()).rstrip("/")
    if not base:
        return ""
    return f"{base}/.well-known/openid-configuration"


def _http_get_json(url: str) -> dict:
    response = requests.get(url, timeout=HTTP_TIMEOUT, headers={"Accept": "application/json"})
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ArcanaOIDCError(f"Risposta JSON non valida da {url}")
    return data


def get_oidc_config(*, force_refresh: bool = False) -> dict:
    """Scarica (e mette in cache) il documento di discovery OIDC."""
    issuer = issuer_url()
    if not issuer:
        raise ArcanaOIDCError("Issuer Arcana SSO non configurato")

    cache_key = f"{DISCOVERY_CACHE_PREFIX}{issuer}"
    if not force_refresh:
        cached = cache.get(cache_key)
        if isinstance(cached, dict) and cached.get("authorization_endpoint"):
            return cached

    url = discovery_url(issuer)
    try:
        config = _http_get_json(url)
    except Exception as exc:
        raise ArcanaOIDCError(f"Discovery OIDC non disponibile: {exc}") from exc

    discovered_issuer = str(config.get("issuer") or "").strip().rstrip("/")
    if discovered_issuer and discovered_issuer != issuer:
        raise ArcanaOIDCError(
            f"Issuer discovery ({discovered_issuer}) diverso da ARCANA_SSO_BASE_URL ({issuer})"
        )
    for required in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not str(config.get(required) or "").strip():
            raise ArcanaOIDCError(f"Discovery OIDC senza {required}")

    cache.set(cache_key, config, timeout=DISCOVERY_TTL)
    return config


def get_jwks(*, force_refresh: bool = False) -> dict:
    """Scarica (e mette in cache) le chiavi pubbliche JWKS."""
    config = get_oidc_config()
    jwks_uri = str(config.get("jwks_uri") or "").strip()
    cache_key = f"{JWKS_CACHE_PREFIX}{jwks_uri}"
    if not force_refresh:
        cached = cache.get(cache_key)
        if isinstance(cached, dict) and cached.get("keys"):
            return cached
    try:
        jwks = _http_get_json(jwks_uri)
    except Exception as exc:
        raise ArcanaOIDCError(f"JWKS non disponibile: {exc}") from exc
    if not isinstance(jwks.get("keys"), list) or not jwks["keys"]:
        raise ArcanaOIDCError("JWKS senza chiavi")
    cache.set(cache_key, jwks, timeout=JWKS_TTL)
    return jwks


def _jwk_set(jwks: dict) -> jwk.JWKSet:
    return jwk.JWKSet.from_json(json.dumps(jwks))


def _decode_jwt_header(token: str) -> dict:
    try:
        header_b64 = token.split(".", 1)[0]
        pad = "=" * ((4 - len(header_b64) % 4) % 4)
        import base64

        raw = base64.urlsafe_b64decode(header_b64 + pad)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _audience_ok(aud: Any, client_id: str) -> bool:
    if isinstance(aud, (list, tuple)):
        return client_id in [str(x) for x in aud]
    return str(aud or "") == client_id


def verify_id_token(id_token: str, *, nonce: str, client_id: str, issuer: str | None = None) -> dict:
    """
    Verifica firma, issuer, audience, scadenza e nonce dell'id_token.
    """
    token = (id_token or "").strip()
    if not token or token.count(".") < 2:
        raise ArcanaOIDCError("id_token mancante o malformato")

    expected_issuer = (issuer or issuer_url()).rstrip("/")
    header = _decode_jwt_header(token)
    alg = str(header.get("alg") or "").strip()
    if alg not in ALLOWED_ID_TOKEN_ALGS:
        raise ArcanaOIDCError(f"Algoritmo id_token non ammesso: {alg or '-'}")

    def _verify_with(jwks: dict) -> dict:
        verified = jwcrypto_jwt.JWT(key=_jwk_set(jwks), jwt=token, algs=list(ALLOWED_ID_TOKEN_ALGS))
        claims = json.loads(verified.claims)
        if not isinstance(claims, dict):
            raise ArcanaOIDCError("Claim id_token non validi")
        return claims

    try:
        claims = _verify_with(get_jwks())
    except ArcanaOIDCError:
        raise
    except Exception:
        # Rotazione chiavi: un retry con JWKS fresco.
        try:
            claims = _verify_with(get_jwks(force_refresh=True))
        except Exception as exc:
            raise ArcanaOIDCError(f"Firma id_token non valida: {exc}") from exc

    token_issuer = str(claims.get("iss") or "").strip().rstrip("/")
    if token_issuer != expected_issuer:
        raise ArcanaOIDCError("Issuer id_token non valido")
    if not _audience_ok(claims.get("aud"), client_id):
        raise ArcanaOIDCError("Audience id_token non valida")
    aud = claims.get("aud")
    if isinstance(aud, (list, tuple)) and len(aud) > 1:
        azp = str(claims.get("azp") or "").strip()
        if azp and azp != client_id:
            raise ArcanaOIDCError("azp id_token non valido")

    now = int(time.time())
    try:
        exp = int(claims.get("exp"))
    except (TypeError, ValueError) as exc:
        raise ArcanaOIDCError("id_token senza exp") from exc
    if exp < now - JWT_LEEWAY_SECONDS:
        raise ArcanaOIDCError("id_token scaduto")

    iat = claims.get("iat")
    if iat is not None:
        try:
            if int(iat) > now + JWT_LEEWAY_SECONDS:
                raise ArcanaOIDCError("id_token iat nel futuro")
        except (TypeError, ValueError) as exc:
            raise ArcanaOIDCError("id_token iat non valido") from exc

    expected_nonce = (nonce or "").strip()
    token_nonce = str(claims.get("nonce") or "").strip()
    if expected_nonce and token_nonce != expected_nonce:
        raise ArcanaOIDCError("Nonce id_token non valido")

    if not str(claims.get("sub") or "").strip():
        raise ArcanaOIDCError("id_token senza sub")
    return claims


def exchange_authorization_code(
    *,
    code: str,
    redirect_uri: str,
    client_id: str,
    client_secret: str,
    code_verifier: str,
) -> dict:
    """Scambia il code OIDC con access_token / id_token / refresh_token."""
    config = get_oidc_config()
    token_endpoint = str(config.get("token_endpoint") or "").strip()
    payload = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": code_verifier,
    }
    if client_secret:
        payload["client_secret"] = client_secret
    try:
        response = requests.post(
            token_endpoint,
            data=payload,
            timeout=HTTP_TIMEOUT,
            headers={"Accept": "application/json"},
        )
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        raise ArcanaOIDCError(f"Scambio token fallito: {exc}") from exc
    if not isinstance(data, dict):
        raise ArcanaOIDCError("Risposta token non valida")
    return data


def fetch_userinfo(access_token: str) -> dict:
    """Legge i claim utente dall'endpoint userinfo OIDC."""
    config = get_oidc_config()
    userinfo_endpoint = str(config.get("userinfo_endpoint") or "").strip()
    if not userinfo_endpoint:
        return {}
    try:
        response = requests.get(
            userinfo_endpoint,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "Cache-Control": "no-cache",
            },
            timeout=HTTP_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        raise ArcanaOIDCError(f"Userinfo fallito: {exc}") from exc
    return data if isinstance(data, dict) else {}


def merge_oidc_profile(id_claims: dict, userinfo: dict) -> dict:
    """
    Unisce id_token (fonte primaria, già verificato) e userinfo.
    I claim dell'id_token vincono in caso di conflitto.
    """
    merged = dict(userinfo or {})
    for key, value in (id_claims or {}).items():
        if value is not None:
            merged[key] = value
    # Alias utili al mapping locale e alla UI HR legacy.
    if not merged.get("username"):
        merged["username"] = (
            merged.get("preferred_username") or merged.get("name") or ""
        )
    if merged.get("given_name") and not merged.get("nome"):
        merged["nome"] = merged.get("given_name")
    if merged.get("family_name") and not merged.get("cognome"):
        merged["cognome"] = merged.get("family_name")
    return merged


def email_is_verified(profile: dict) -> bool:
    """True se il claim manca (l'IdP già filtra) o è esplicitamente vero."""
    if "email_verified" not in (profile or {}):
        return True
    value = profile.get("email_verified")
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes"}


def end_session_url(*, return_to: str, client_id: str) -> str:
    """URL di logout RP-initiated, oppure stringa vuota se discovery fallisce."""
    try:
        config = get_oidc_config()
    except ArcanaOIDCError:
        logger.exception("Arcana OIDC: discovery fallita in logout")
        return ""
    endpoint = str(config.get("end_session_endpoint") or "").strip()
    if not endpoint:
        return ""
    from urllib.parse import urlencode

    params = {"client_id": client_id, "post_logout_redirect_uri": return_to}
    separator = "&" if "?" in endpoint else "?"
    return f"{endpoint}{separator}{urlencode(params)}"


def probe_oidc_reachable() -> bool:
    """True se la discovery OIDC risponde."""
    url = discovery_url()
    if not url:
        return False
    try:
        response = requests.get(url, timeout=3.5, allow_redirects=True)
        return response.status_code < 500
    except Exception:
        return False


def authorization_redirect_url(params: dict) -> str:
    config = get_oidc_config()
    endpoint = str(config.get("authorization_endpoint") or "").strip()
    from urllib.parse import urlencode

    return f"{endpoint}?{urlencode(params)}"
