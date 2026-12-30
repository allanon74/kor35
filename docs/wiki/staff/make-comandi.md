# Comandi Make KOR35

Helper nella **root del monorepo**. Profili: `dev-home`, `dev-office`, `mirror`, `prod`.

```bash
make help
make <target> ENV=dev-home
```

Documentazione estesa: `docs/DOCKER_ENVIRONMENTS_RUNBOOK.md`, `config/docker/SYNC.md`.

---

## Setup e stack Docker

| Comando | Descrizione |
|---------|-------------|
| `make env ENV=<profilo>` | Crea/attiva `backend/.env.<profilo>` |
| `make setup` | Runtime + build frontend (dev) |
| `make up ENV=<profilo>` | Avvia stack (build + collectstatic) |
| `make up-no-build ENV=<profilo>` | Avvio senza rebuild immagini |
| `make up-no-static ENV=<profilo>` | Avvio senza collectstatic |
| `make down ENV=<profilo>` | Stop stack |
| `make down-volumes ENV=<profilo>` | Stop + rimozione volumi |
| `make status ENV=<profilo>` | Stato container |
| `make logs ENV=<profilo>` | Log live |
| `make cleanup-legacy` | Rimuove container legacy `kor35_wsl_*` |

**Opzioni utili**

- `RECREATE_FRONTEND=1` — dopo reboot WSL/Docker (dev-home)
- `ALLOW_DB_REINIT=1` — consente re-init DB se volume mancante
- `CLEANUP_LEGACY=1` — pulizia container legacy prima di `up`

---

## Migrazioni e statici

| Comando | Descrizione |
|---------|-------------|
| `make migrate ENV=<profilo>` | `migrate` nel container backend |
| `make makemigrations ENV=<profilo>` | Crea migrazioni (`MAKEMIGRATIONS_APP=personaggi` opzionale) |
| `make collectstatic ENV=<profilo>` | Collectstatic nel backend |

---

## Restart e deploy codice

| Comando | Descrizione |
|---------|-------------|
| `make restart-fe ENV=<profilo>` | Build React + restart nginx (skip npm su prod/mirror) |
| `make restart-fe-pilot ENV=<profilo>` | Build console pilota + reload nginx |
| `make restart-be ENV=<profilo>` | Restart backend + daphne |
| `make restart ENV=<profilo>` | `restart-fe` + `restart-be` |
| `make deploy-be ENV=<profilo>` | Rebuild backend/daphne + migrate + collectstatic |

**Opzioni su `restart-be` / `restart`**

- `RUN_MIGRATIONS=1`
- `RUN_PIP_INSTALL=1`
- `RUN_COLLECTSTATIC=1`

---

## Sync database e media (edge)

Master = `ENV=prod`. Replica = `dev-office`, `mirror`.

| Comando | Descrizione |
|---------|-------------|
| `make sync-db ENV=<profilo>` | Pull-only DB (`SYNC_SINCE=ISO` opzionale) |
| `make sync-db-full ENV=<profilo>` | Pull completo da 1970 (serve se un apply defer ha fatto avanzare `since` senza salvare i record, es. compiti staff, Prestigio, fattori KORP). Sulla replica: pull full **prima** di un push verso il master |
| `make sync-db-diagnose ENV=<profilo>` | Pull + diagnostica SegnoZodiacale |
| `make sync-db-full-diagnose ENV=<profilo>` | Full pull + diagnostica |
| `make sync-media` | Pull media via rsync (`.env.sync-media`) |
| `make sync-media-push` | Push media verso master |
| `make check-media ENV=<profilo>` | Path media mancanti (default prefix `social/rubriche`) |
| `make repair-rubriche-media ENV=<profilo>` | Ripara path rubriche cercando basename su disco (`DRY_RUN=1`) |
| `make mirror-resync-after-event ENV=mirror` | Post-evento: full DB diagnose + media push + pull |

---

## Certificati TLS

| Dominio | Nodo | Cartella | Automazione |
|---------|------|----------|-------------|
| `www.kor35.it` | prod + mirror | `certs/` | `make install-prod-tls-automation ENV=prod` + timer sync mirror |
| `kor35.ddns.net` | solo mirror | `certs_ddns/` | `make install-mirror-ddns-tls ENV=mirror` |

| Comando | Descrizione |
|---------|-------------|
| `make sync-certs-to-mirror ENV=prod` | Su prod: copia `certs/` sul mirror Pi |
| `make sync-certs-prod-to-mirror` | Da PC dev: relay SSH prod → mirror |
| `make refresh-prod-docker-tls ENV=prod` | Su prod: LE → `nginx-docker/certs/` |
| `make install-prod-tls-automation ENV=prod` | Webroot certbot + hook + timer mirror |
| `make install-mirror-ddns-tls ENV=mirror` | Sul Pi: certbot `kor35.ddns.net` + timer |
| `make mirror-renew-ddns-tls ENV=mirror FORCE=1` | Rinnovo immediato DDNS sul Pi |
| `sudo make install-mirror-noip ENV=mirror` | Sul Pi: client No-IP (il DNS segue il Raspberry) |
| `sudo make mirror-noip-update ENV=mirror FORCE=1` | Aggiorna subito `kor35.ddns.net` |
| `sudo make install-mirror-tunnel ENV=mirror` | Sul Pi: galleria SSH verso prod |
| `sudo make mirror-tunnel-up ENV=mirror` | Riavvia la galleria |
| `make mirror-tunnel-status ENV=mirror` | Stato galleria sul Pi |
| `sudo make install-prod-mirror-tunnel ENV=prod` | Su prod: vhost `mirror.kor35.it` + certificato |
| `make mirror-tunnel-pair` | Da PC dev: installa prod e Pi e avvia la galleria |

Script: `scripts/sync_tls_certs_to_mirror.sh`, `scripts/mirror_renew_ddns_tls.sh`. Host mirror: `pi@kor35.ddns.net:10022`.

---

## Pilotaggio

| Comando | Descrizione |
|---------|-------------|
| `make pilot-tick ENV=<profilo>` | Tick motore (one-shot) |
| `make pilot-tick-restart ENV=<profilo>` | Restart servizio `pilot_tick` |
| `make pilot-tick-loop ENV=<profilo>` | Worker foreground (debug) |
| `make pilot-tick-stop ENV=<profilo>` | Disabilita tick runtime |
| `make seed-componenti-nave ENV=<profilo>` | Placeholder catalogo 10 componenti nave (once per nodo; vedi `componenti-nave-riparazione`) |

Opzioni `seed-componenti-nave`:

- `COMPONENTI_NAVE_SKIP_IF_COMPLETE=1` (default) — nessuna azione se i 10 mattoni esistono
- `COMPONENTI_NAVE_SKIP_IF_COMPLETE=0` — integra record mancanti
- `COMPONENTI_NAVE_FORCE_COPPIE=1` — ricrea coppie opposte

---

## Mirror Pi — rete (sul Pi)

| Comando | Descrizione |
|---------|-------------|
| `make mirror-network-check ENV=mirror` | Diagnostica rete + stack |
| `sudo make mirror-configure ENV=mirror MIRROR_NETWORK_MODE=router` | Install + modalità |
| `sudo make mirror-install-network MIRROR_NETWORK_AUTO_BOOT=0` | Solo install unit |
| `sudo make mirror-reinstall-units ENV=mirror` | Reinstalla solo le unit systemd da repo |
| `sudo make mirror-ensure-emergency-wifi ENV=mirror` | Riaccende hotspot `Pi_Emergenza` |
| `sudo make mirror-network-mode MIRROR_NETWORK_MODE=event` | Switch router/event/misto/auto |

`MIRROR_NETWORK_MODE`: `router` | `event` | `misto` | `auto`  
Dalla WiFi `Pi_Emergenza` si può cambiare modalità senza SSH: `http://10.42.0.1:8095/` o `http://pi.local/`.  
`MIRROR_NETWORK_AUTO_BOOT=0` — preserva hotspot NetworkManager `Hotspot-Emergenza`.

---

## Mirror Pi — da PC dev (SSH)

SSH: `kor35-mirror` → `kor35.ddns.net:10022`, utente `pi`.

| Comando | Descrizione |
|---------|-------------|
| `make mirror-pi-check` | Diagnostica remota |
| `make mirror-pi-pull` | `git pull` sul Pi |
| `make mirror-pi-install-network MIRROR_NETWORK_AUTO_BOOT=0` | Install/aggiorna unit rete |
| `make mirror-pi-network-mode MIRROR_NETWORK_MODE=router` | Cambio modalità |
| `make mirror-pi-configure MIRROR_NETWORK_MODE=router` | Pull + install + mode + check |
| `make mirror-pi-update` | Pull + install (senza cambio mode) |
| `make mirror-pi-install-noip` | Installa il client No-IP sul Pi |

---

## Card Studio / Sette Elegie

| Comando | Descrizione |
|---------|-------------|
| `make bootstrap-kor35-mse-template ENV=<profilo> CAMPAGNA_SLUG=kor35` | Template MSE `kor35-standard` + seed demo 29 carte |
| `make seed-carte-esempio ENV=<profilo> CAMPAGNA_SLUG=kor35 CARTE_ESEMPIO_FORCE=1` | Solo seed/aggiorna mazzo demo |
| `make card-editor-build ENV=<profilo>` | Build SPA Card Studio → `/cardeditor/` |
| `make card-editor-dev ENV=dev-office` | Vite Card Editor con proxy API |

Guida staff: Wiki «Card Studio — carta Sette Elegie» (`staff-card-studio-sette-elegie`).

---

## Shell Android (Capacitor)

Node sull’host (non nel container). Da WSL + Android Studio su Windows:

| Comando | Descrizione |
|---------|-------------|
| `make android-sync` | Build PWA + `npx cap sync android` |
| `make android-sync WIN=1` | Come sopra + robocopy su `C:/dev/kor35-app` |
| `make android-path` | Stampa il path UNICO da aprire in Android Studio |
| `make android-open WIN=1` | Stampa il path da aprire in Android Studio |

Apri in Studio **`C:\dev\kor35-app\android`** (non `C:\dev\kor35-android` né `\\wsl.localhost\...`). AGP pinnato a **8.10.1** per lo Studio attuale. Dettaglio: `docs/ANDROID_CAPACITOR.md`.

---

## Backup e Wiki staff

| Comando | Descrizione |
|---------|-------------|
| `make backup-db ENV=prod` | Dump DB + rotazione (ultimi 10 dump) |
| `sudo make install-prod-db-backup ENV=prod` | Su prod: abilita timer systemd backup DB alle 06:00 (`RUN_NOW=1` per test immediato) |
| `make prod-turn-prepare` | Secret HMAC + ufw TURN sul droplet (chiamate vocali fallback) |
| `make wiki-staff-sync ENV=dev-home` | Aggiorna pagine Wiki staff da `docs/wiki/staff/` |
| `make wiki-staff-sync ENV=dev-home WIKI_STAFF_FORCE=1` | Sovrascrive contenuto Wiki staff da repo |
| `make wiki-carte-sync ENV=dev-home` | Aggiorna bozza regolamento carte da `docs/wiki/carte/` |
| `make wiki-carte-sync ENV=dev-home WIKI_CARTE_FORCE=1` | Sovrascrive pagina regolamento carte già in Wiki |
| Dashboard staff → Manuali PDF | Pannello «Wiki operatività tecnica» (stesso effetto, richiede Master+) |
| Dashboard staff → Carte → Config | Sync regolamento carte da repo (o `make wiki-carte-sync`) |

---

## Produzione (riferimento)

SSH prod: alias `kor35-prod`, utente `deploy`, path `/srv/kor35`.

```bash
make status ENV=prod
make logs ENV=prod
make migrate ENV=prod
make prod-turn-prepare
```

Vedi `.cursor/rules/prod-docker-ops.mdc` (TURN fallback Pi giù).
