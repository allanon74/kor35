# Arcana Domine — SSO OpenID Connect

KOR35 autentica i giocatori con **OpenID Connect** (authorization code + PKCE) sul nuovo sito Arcana Domine.

La guida WordPress `docs/ARCANA_SSO_V2_GUIDE.html` descrive il vecchio plugin `ad-sso/v2` e non va più usata per configurare il login.

## Discovery

Non configurare gli endpoint a mano. Il backend legge:

```text
{ARCANA_SSO_BASE_URL}/.well-known/openid-configuration
```

Issuer attuale:

```text
https://production.arcanadomine.it/api/auth
```

Più avanti l'issuer passerà a `https://arcanadomine.it/api/auth`: basterà aggiornare `ARCANA_SSO_BASE_URL`.

L'`id_token` è un JWT firmato **EdDSA**. La verifica usa le chiavi pubbliche di `/api/auth/jwks`.

Scope richiesti:

```text
openid profile email offline_access membership real_name
```

## Redirect URI da registrare sul client Arcana

Produzione:

- `https://www.kor35.it/api/auth/arcana/callback/`

Test / ambienti:

- mirror: `https://kor35.ddns.net/api/auth/arcana/callback/`
- dev-home: `http://localhost:8080/api/auth/arcana/callback/`
- dev-office: `http://localhost:8081/api/auth/arcana/callback/`

Post-logout (logout OIDC):

- produzione: `https://www.kor35.it/login`
- mirror: `https://kor35.ddns.net/login`
- locale: `http://localhost:8080/login` e `http://localhost:8081/login`

Dopo la registrazione, valorizzare `ARCANA_SSO_CLIENT_ID` e `ARCANA_SSO_CLIENT_SECRET` nel file env del profilo (`backend/.env.prod`, `.env.mirror`, …) e impostare `ARCANA_SSO_ENABLED=True`.

## Variabili

Vedi i template `config/env_templates/backend.<profilo>.env.example`.

| Variabile | Ruolo |
|---|---|
| `ARCANA_SSO_ENABLED` | Accende il pulsante e gli endpoint `/api/auth/arcana/` |
| `ARCANA_SSO_BASE_URL` | Issuer OIDC |
| `ARCANA_SSO_CLIENT_ID` / `SECRET` | Client registrato su Arcana |
| `ARCANA_SSO_REDIRECT_URI` | Callback backend, deve coincidere con quella registrata |
| `ARCANA_SSO_SCOPES` | Default: scope OIDC richiesti da Arcana |

## Mapping locale

- Identità stabile: claim `sub` → `ArcanaSSOIdentity.provider_sub`
- Al primo login dopo il cambio sito, se il `sub` è nuovo ma l'email coincide con un'identità Arcana già salvata, KOR35 aggiorna il `sub` e riusa l'utente locale
- `given_name` / `family_name` possono essere `null` se l'anagrafica non è compilata
- `membership.valid` alimenta il badge «In regola con AD»
- Accesso solo con email verificata (controllo anche lato KOR35 se il claim è presente)

## Test

```bash
cd config/docker
KOR35_BACKEND_ENV_FILE="$(pwd)/../../backend/.env.dev-home" \
docker compose -f compose.base.yml -f compose.dev-home.yml exec -T backend \
  python manage.py test personaggi.tests_arcana_sso_oidc -v 2 --keepdb
```
