"""
Test SSO Arcana Domine sul nuovo modello OpenID Connect.
"""
from __future__ import annotations

import json
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from jwcrypto import jwk, jwt as jwcrypto_jwt
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from personaggi.arcana_oidc import merge_oidc_profile, verify_id_token
from personaggi.models import ArcanaSSOIdentity
from personaggi.sso import STATE_CACHE_PREFIX


ISSUER = "https://production.arcanadomine.it/api/auth"
CLIENT_ID = "kor35-test-client"
CLIENT_SECRET = "kor35-test-secret"
REDIRECT_URI = "https://www.kor35.it/api/auth/arcana/callback/"

DISCOVERY = {
    "issuer": ISSUER,
    "authorization_endpoint": f"{ISSUER}/oauth2/authorize",
    "token_endpoint": f"{ISSUER}/oauth2/token",
    "userinfo_endpoint": f"{ISSUER}/oauth2/userinfo",
    "jwks_uri": f"{ISSUER}/jwks",
    "end_session_endpoint": f"{ISSUER}/oauth2/end-session",
}


def _make_signing_key():
    key = jwk.JWK.generate(kty="OKP", crv="Ed25519")
    kid = key.thumbprint()
    key.kid = kid
    public = json.loads(key.export_public())
    public["kid"] = kid
    public["alg"] = "EdDSA"
    public["use"] = "sig"
    return key, {"keys": [public]}


def _sign_id_token(key, claims: dict) -> str:
    token = jwcrypto_jwt.JWT(
        header={"alg": "EdDSA", "kid": key.kid},
        claims=claims,
    )
    token.make_signed_token(key)
    return token.serialize()


SSO_SETTINGS = dict(
    ARCANA_SSO_ENABLED=True,
    ARCANA_SSO_BASE_URL=ISSUER,
    ARCANA_SSO_CLIENT_ID=CLIENT_ID,
    ARCANA_SSO_CLIENT_SECRET=CLIENT_SECRET,
    ARCANA_SSO_REDIRECT_URI=REDIRECT_URI,
    ARCANA_SSO_FRONTEND_LOGIN_PATH="/login",
    ARCANA_SSO_SCOPES="openid profile email offline_access membership real_name",
    ARCANA_SSO_AUTHORIZE_MAX_AGE="0",
)


@override_settings(**SSO_SETTINGS)
class ArcanaOIDCLoginFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.key, self.jwks = _make_signing_key()

    def _http_get(self, url, *args, **kwargs):
        class Resp:
            def __init__(self, payload, status=200):
                self._payload = payload
                self.status_code = status

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(f"HTTP {self.status_code}")

            def json(self):
                return self._payload

        if url.endswith("/.well-known/openid-configuration"):
            return Resp(DISCOVERY)
        if url.endswith("/jwks"):
            return Resp(self.jwks)
        if url.endswith("/oauth2/userinfo"):
            return Resp(
                {
                    "sub": "abc123",
                    "email": "mario@example.com",
                    "email_verified": True,
                    "preferred_username": "mrossi",
                    "given_name": "Mario",
                    "family_name": "Rossi",
                    "membership": {"valid": True, "year": 2026},
                }
            )
        if url.endswith("/.well-known/openid-configuration") or "openid-configuration" in url:
            return Resp(DISCOVERY)
        raise AssertionError(f"GET inatteso: {url}")

    def test_login_redirige_a_authorize_con_pkce_nonce_e_scope(self):
        with patch("personaggi.arcana_oidc.requests.get", side_effect=self._http_get):
            response = self.client.get("/api/auth/arcana/login/", {"next": "/app"})
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response["Location"])
        self.assertEqual(
            f"{parsed.scheme}://{parsed.netloc}{parsed.path}",
            DISCOVERY["authorization_endpoint"],
        )
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["response_type"], ["code"])
        self.assertEqual(qs["client_id"], [CLIENT_ID])
        self.assertEqual(qs["redirect_uri"], [REDIRECT_URI])
        self.assertEqual(qs["code_challenge_method"], ["S256"])
        self.assertEqual(qs["prompt"], ["login"])
        self.assertEqual(
            qs["scope"],
            ["openid profile email offline_access membership real_name"],
        )
        self.assertTrue(qs["state"][0])
        self.assertTrue(qs["nonce"][0])
        self.assertTrue(qs["code_challenge"][0])
        cached = cache.get(f"{STATE_CACHE_PREFIX}{qs['state'][0]}")
        self.assertEqual(cached["nonce"], qs["nonce"][0])
        self.assertTrue(cached["code_verifier"])

    def test_callback_verifica_id_token_e_crea_utente(self):
        nonce = "nonce-test"
        state = "state-test"
        cache.set(
            f"{STATE_CACHE_PREFIX}{state}",
            {"code_verifier": "verifier-test", "nonce": nonce, "next_path": "/app"},
            timeout=600,
        )
        now = int(time.time())
        id_token = _sign_id_token(
            self.key,
            {
                "iss": ISSUER,
                "aud": CLIENT_ID,
                "sub": "abc123",
                "nonce": nonce,
                "exp": now + 300,
                "iat": now,
                "name": "mrossi",
                "preferred_username": "mrossi",
                "email": "mario@example.com",
                "email_verified": True,
                "given_name": "Mario",
                "family_name": "Rossi",
                "membership": {"valid": True, "year": 2026},
            },
        )

        def http_post(url, *args, **kwargs):
            class Resp:
                status_code = 200

                def raise_for_status(self):
                    return None

                def json(self):
                    return {
                        "access_token": "access-1",
                        "id_token": id_token,
                        "token_type": "Bearer",
                    }

            self.assertEqual(url, DISCOVERY["token_endpoint"])
            data = kwargs.get("data") or {}
            self.assertEqual(data.get("code_verifier"), "verifier-test")
            self.assertEqual(data.get("grant_type"), "authorization_code")
            return Resp()

        with patch("personaggi.arcana_oidc.requests.get", side_effect=self._http_get), patch(
            "personaggi.arcana_oidc.requests.post", side_effect=http_post
        ):
            response = self.client.get(
                "/api/auth/arcana/callback/",
                {"code": "auth-code", "state": state, "iss": ISSUER},
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn("arcana_ticket=", response["Location"])
        user = User.objects.get(email="mario@example.com")
        self.assertEqual(user.first_name, "Mario")
        self.assertEqual(user.last_name, "Rossi")
        identity = ArcanaSSOIdentity.objects.get(provider_sub="abc123")
        self.assertEqual(identity.user_id, user.id)
        self.assertEqual(identity.ad_profile_json.get("membership"), {"valid": True, "year": 2026})
        self.assertTrue(Token.objects.filter(user=user).exists())

    def test_callback_rifiuta_nonce_errato(self):
        state = "state-bad-nonce"
        cache.set(
            f"{STATE_CACHE_PREFIX}{state}",
            {"code_verifier": "verifier-test", "nonce": "nonce-atteso", "next_path": "/app"},
            timeout=600,
        )
        now = int(time.time())
        id_token = _sign_id_token(
            self.key,
            {
                "iss": ISSUER,
                "aud": CLIENT_ID,
                "sub": "abc123",
                "nonce": "nonce-sbagliato",
                "exp": now + 300,
                "iat": now,
                "email": "mario@example.com",
                "email_verified": True,
            },
        )

        def http_post(url, *args, **kwargs):
            class Resp:
                status_code = 200

                def raise_for_status(self):
                    return None

                def json(self):
                    return {"access_token": "access-1", "id_token": id_token}

            return Resp()

        with patch("personaggi.arcana_oidc.requests.get", side_effect=self._http_get), patch(
            "personaggi.arcana_oidc.requests.post", side_effect=http_post
        ):
            response = self.client.get(
                "/api/auth/arcana/callback/",
                {"code": "auth-code", "state": state},
            )
        self.assertEqual(response.status_code, 302)
        self.assertIn("arcana_error=callback_failed", response["Location"])
        self.assertFalse(User.objects.filter(email="mario@example.com").exists())

    def test_callback_rilancia_identita_legacy_via_email(self):
        user = User.objects.create_user(
            username="legacy.mario",
            email="mario@example.com",
            password="unused",
        )
        ArcanaSSOIdentity.objects.create(
            user=user,
            provider_sub="40",
            email_snapshot="mario@example.com",
            username_snapshot="mrossi",
            ad_profile_json={"sub": "40", "ruoli": ["socio"]},
        )
        state = "state-migrate"
        nonce = "nonce-migrate"
        cache.set(
            f"{STATE_CACHE_PREFIX}{state}",
            {"code_verifier": "verifier-test", "nonce": nonce, "next_path": "/app"},
            timeout=600,
        )
        now = int(time.time())
        id_token = _sign_id_token(
            self.key,
            {
                "iss": ISSUER,
                "aud": CLIENT_ID,
                "sub": "abc123",
                "nonce": nonce,
                "exp": now + 300,
                "iat": now,
                "email": "mario@example.com",
                "email_verified": True,
                "preferred_username": "mrossi",
                "given_name": None,
                "family_name": None,
                "membership": {"valid": False, "year": 2026},
            },
        )

        def http_post(url, *args, **kwargs):
            class Resp:
                status_code = 200

                def raise_for_status(self):
                    return None

                def json(self):
                    return {"access_token": "access-1", "id_token": id_token}

            return Resp()

        with patch("personaggi.arcana_oidc.requests.get", side_effect=self._http_get), patch(
            "personaggi.arcana_oidc.requests.post", side_effect=http_post
        ):
            response = self.client.get(
                "/api/auth/arcana/callback/",
                {"code": "auth-code", "state": state},
            )
        self.assertEqual(response.status_code, 302)
        self.assertIn("arcana_ticket=", response["Location"])
        self.assertEqual(User.objects.filter(email="mario@example.com").count(), 1)
        identity = ArcanaSSOIdentity.objects.get(user=user)
        self.assertEqual(identity.provider_sub, "abc123")

    def test_password_status_usa_membership(self):
        user = User.objects.create_user(username="socio", email="socio@example.com", password="x")
        ArcanaSSOIdentity.objects.create(
            user=user,
            provider_sub="abc123",
            ad_profile_json={"membership": {"valid": True, "year": 2026}},
        )
        self.client.force_authenticate(user)
        response = self.client.get("/api/auth/arcana/password-status/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["ad_status"]["code"], "compliant")
        self.assertIn("2026", response.data["ad_status"]["label"])

    def test_staff_profiles_espone_claim_oidc(self):
        admin = User.objects.create_superuser(
            username="staff.ad",
            email="staff.ad@example.com",
            password="x",
        )
        ArcanaSSOIdentity.objects.create(
            user=admin,
            provider_sub="abc123",
            ad_profile_json={
                "sub": "abc123",
                "preferred_username": "mrossi",
                "given_name": "Mario",
                "family_name": "Rossi",
                "email": "mario@example.com",
                "email_verified": True,
                "membership": {"valid": True, "year": 2026},
            },
        )
        self.client.force_authenticate(admin)
        response = self.client.get("/api/auth/arcana/staff/profiles/")
        self.assertEqual(response.status_code, 200)
        hr = response.data[0]["arcana_profile_hr"]
        self.assertEqual(hr["username"], "mrossi")
        self.assertEqual(hr["nome"], "Mario")
        self.assertEqual(hr["cognome"], "Rossi")
        self.assertEqual(hr["membership"]["year"], 2026)

    def test_logout_usa_end_session(self):
        with patch("personaggi.arcana_oidc.requests.get", side_effect=self._http_get):
            response = self.client.get(
                "/api/auth/arcana/frontchannel-logout/",
                {"return_to": "/login"},
            )
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response["Location"])
        self.assertEqual(
            f"{parsed.scheme}://{parsed.netloc}{parsed.path}",
            DISCOVERY["end_session_endpoint"],
        )
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["client_id"], [CLIENT_ID])
        self.assertEqual(qs["post_logout_redirect_uri"], ["https://www.kor35.it/login"])


@override_settings(**SSO_SETTINGS)
class ArcanaOIDCTokenVerifyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.key, self.jwks = _make_signing_key()

    def test_verify_id_token_ok(self):
        now = int(time.time())
        token = _sign_id_token(
            self.key,
            {
                "iss": ISSUER,
                "aud": CLIENT_ID,
                "sub": "abc123",
                "nonce": "n1",
                "exp": now + 120,
                "iat": now,
            },
        )

        def http_get(url, *args, **kwargs):
            class Resp:
                status_code = 200

                def raise_for_status(self):
                    return None

                def json(self_inner):
                    if "openid-configuration" in url:
                        return DISCOVERY
                    return self.jwks

            return Resp()

        with patch("personaggi.arcana_oidc.requests.get", side_effect=http_get):
            claims = verify_id_token(token, nonce="n1", client_id=CLIENT_ID, issuer=ISSUER)
        self.assertEqual(claims["sub"], "abc123")

    def test_merge_profile_preferisce_id_token_e_alias_nomi(self):
        merged = merge_oidc_profile(
            {
                "sub": "abc123",
                "given_name": "Mario",
                "family_name": "Rossi",
                "preferred_username": "mrossi",
            },
            {"sub": "other", "email": "mario@example.com"},
        )
        self.assertEqual(merged["sub"], "abc123")
        self.assertEqual(merged["email"], "mario@example.com")
        self.assertEqual(merged["nome"], "Mario")
        self.assertEqual(merged["cognome"], "Rossi")
        self.assertEqual(merged["username"], "mrossi")
