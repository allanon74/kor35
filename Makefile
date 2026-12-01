SHELL := /bin/bash

# Profili supportati: dev-home, dev-office, mirror, prod
ENV ?= dev-home
CLEANUP_LEGACY ?= 0
SYNC_SINCE ?=
RUN_MIGRATIONS ?= 0
RUN_PIP_INSTALL ?= 0
RUN_COLLECTSTATIC ?= 0
RECREATE_FRONTEND ?= 0
ALLOW_DB_REINIT ?= 0
MAKEMIGRATIONS_APP ?=
COMPOSE_PROJECT_NAME_ARG = $(if $(filter mirror,$(ENV)),COMPOSE_PROJECT_NAME=kor35-replica,$(if $(filter prod,$(ENV)),COMPOSE_PROJECT_NAME=kor35-prod,))

MIRROR_NETWORK_AUTO_BOOT ?= 0
MIRROR_PI_GIT_REF ?= main

.PHONY: android-apk android-sync android-open android-path android-doctor android-reset-studio help setup env up up-no-build up-no-static down down-volumes logs status collectstatic migrate makemigrations restart restart-fe restart-fe-pilot restart-be deploy-be sync-db sync-db-full sync-db-diagnose sync-db-full-diagnose sync-media sync-media-push check-media repair-rubriche-media sync-certs-to-mirror sync-certs-prod-to-mirror refresh-prod-docker-tls install-prod-tls-automation mirror-renew-ddns-tls install-mirror-ddns-tls install-mirror-noip mirror-noip-update mirror-pi-install-noip install-mirror-tunnel mirror-tunnel-up mirror-tunnel-status install-prod-mirror-tunnel prod-install-mirror-tunnel mirror-tunnel-pair mirror-resync-after-event mirror-network-check mirror-network-mode mirror-install-network mirror-configure mirror-reinstall-units mirror-ensure-emergency-wifi mirror-ssh-check mirror-pi-check mirror-pi-pull mirror-pi-install-network mirror-pi-network-mode mirror-pi-configure mirror-pi-update wiki-staff-sync wiki-carte-sync cursor-agents-sync scommesse-sync-programmazione seed-componenti-nave seed-carte-esempio cleanup-legacy backup-db install-prod-db-backup prod-turn-prepare pilot-tick pilot-tick-loop pilot-tick-stop pilot-tick-restart timer-dispatch timer-dispatch-restart card-editor-build card-editor-dev import-mse-dataset import-mse-dataset-dry-run bootstrap-kor35-mse-template bootstrap-kor35-mse-template-dry-run

help:
	@echo "KOR35 monorepo helper"
	@echo ""
	@echo "Uso:"
	@echo "  make <target> [ENV=dev-home|dev-office|mirror|prod]"
	@echo "  opzionale: CLEANUP_LEGACY=1 (rimuove container legacy kor35_wsl_*)"
	@echo "  opzionale restart-be/restart:"
	@echo "    RUN_MIGRATIONS=1   # esegue migrate dopo restart backend/daphne"
	@echo "    RUN_PIP_INSTALL=1  # esegue pip install -r requirements.txt nel container backend"
	@echo "    RUN_COLLECTSTATIC=1 # esegue collectstatic nel container backend"
	@echo "  opzionale up/up-no-build/up-no-static:"
	@echo "    RECREATE_FRONTEND=1 # ricrea nginx frontend (obbligatorio dopo reboot WSL/Docker su dev-home)"
	@echo "    ALLOW_DB_REINIT=1   # override guardrail: consenti ri-init DB se volume manca"
	@echo ""
	@echo "Target principali:"
	@echo "  make env ENV=dev-home        # crea/attiva backend/.env.<env>"
	@echo "  make setup                   # prepara runtime + build frontend"
	@echo "  make android-apk             # APK completo in WSL, SENZA Android Studio (consigliato)"
	@echo "  make android-apk RELEASE=1   # APK release non firmata"
	@echo "  make android-sync            # build React + Capacitor sync Android"
	@echo "  make android-sync WIN=1      # sync + copia; apri SOLO C:\\dev\\kor35-app\\android"
	@echo "  make android-path            # stampa il path UNICO (bloccato) per Android Studio"
	@echo "  make android-doctor WIN=1    # verifica che C:\\dev\\kor35-app\\android sia la root Gradle"
	@echo "  make android-reset-studio WIN=1 # butta .idea/.gradle/build e risincronizza (Studio reimporta)"
	@echo "  make android-open WIN=1      # ricorda il path Windows da aprire"
	@echo "  make up                      # avvia stack (con build + collectstatic)"
	@echo "  make up-no-build             # avvio senza rebuild immagini (obbligatorio mirror offline/evento)"
	@echo "  make up-no-static            # avvio senza collectstatic"
	@echo "  make migrate                 # esegue migrate nel container backend"
	@echo "  make makemigrations          # crea migrazioni (opzionale: MAKEMIGRATIONS_APP=personaggi)"
	@echo "  make status                  # stato container"
	@echo "  make logs                    # log live (tutti i servizi)"
	@echo "  make down                    # stop stack"
	@echo "  make down-volumes            # stop + rimozione volumi"
	@echo "  make cleanup-legacy          # rimuove vecchi container kor35_wsl_*"
	@echo ""
	@echo "Dopo modifiche al codice (stack già avviato):"
	@echo "  make restart-fe ENV=dev-home # rebuild React + riavvio container nginx (frontend)"
	@echo "  make card-editor-build       # build app separata Card Editor in /cardeditor/"
	@echo "  make card-editor-dev ENV=dev-office # avvio Vite Card Editor con proxy API ambiente"
	@echo "  make restart-fe ENV=prod     # su prod/mirror: niente npm locale; solo dir dati + restart frontend (statici da CI/rsync)"
	@echo "  make restart-fe-pilot ENV=dev-home # build console pilota e reload nginx (no npm in prod)"
	@echo "  make pilot-tick ENV=dev-home  # avanza motore pilotaggio (one-shot)"
	@echo "  make pilot-tick-restart ENV=dev-home # restart servizio docker pilot_tick"
	@echo "  make pilot-tick-loop ENV=dev-home # worker tick manuale foreground (debug)"
	@echo "  make pilot-tick-stop ENV=dev-home # disabilita tick runtime (flag)"
	@echo "  make timer-dispatch ENV=dev-home # one-shot webpush timer innesco scaduti"
	@echo "  make timer-dispatch-restart ENV=dev-home # restart worker timer_dispatch"
	@echo "  make seed-componenti-nave ENV=dev-home  # placeholder catalogo 10 componenti (once per nodo)"
	@echo "  make seed-carte-esempio ENV=dev-home    # 29 carte demo Sette Elegie + keyword MVP + combo reliquiario"
	@echo "  make import-mse-dataset ENV=dev-office CAMPAGNA_SLUG=<slug> # import massivo ~/Scaricati/mse"
	@echo "  make import-mse-dataset-dry-run ENV=dev-office CAMPAGNA_SLUG=<slug> # anteprima senza scrivere"
	@echo "  make bootstrap-kor35-mse-template ENV=dev-home CAMPAGNA_SLUG=kor35 # template MSE Sette Elegie + seed demo"
	@echo "  make restart-be ENV=dev-home # riavvia backend + daphne (carica .py aggiornati)"
	@echo "  make deploy-be ENV=prod      # rebuild backend/daphne + restart + migrate + collectstatic"
	@echo "  make restart ENV=dev-home    # restart-fe + restart-be"
	@echo "  make restart ENV=dev-home RUN_MIGRATIONS=1 RUN_PIP_INSTALL=1 RUN_COLLECTSTATIC=1"
	@echo ""
	@echo "Sync (vedi config/docker/SYNC.md — master=prod, replica=dev-office|mirror):"
	@echo "  make sync-db [SYNC_SINCE=ISO_DATETIME] # pull-only DB (backend container)"
	@echo "  make sync-db-full            # pull-only completo da 1970-01-01T00:00:00Z"
	@echo "  make sync-db-diagnose        # pull-only con diagnostica conflitti SegnoZodiacale"
	@echo "  make sync-db-full-diagnose   # full pull + diagnostica conflitti SegnoZodiacale"
	@echo "  make sync-media              # pull-only media via rsync (vedi scripts/sync_media_pull_wsl_pi_like.sh e .env.sync-media)"
	@echo "  make sync-media-push         # push-only media verso master (senza delete)"
	@echo "  make check-media ENV=mirror  # path media mancanti (rubriche default; CHECK_MEDIA_PREFIX= social/…)"
	@echo "  make repair-rubriche-media ENV=mirror  # ripara path rubriche vs file su disco (DRY_RUN=1)"
	@echo "  make sync-certs-to-mirror ENV=prod        # su prod: certs locali → mirror Pi"
	@echo "  make sync-certs-prod-to-mirror            # da dev: SSH prod → mirror (relay)"
	@echo "  make refresh-prod-docker-tls ENV=prod     # su prod: LE → nginx-docker/certs"
	@echo "  make install-prod-tls-automation ENV=prod # su prod: webroot + hook + timer mirror"
	@echo "  make install-mirror-ddns-tls ENV=mirror   # sul Pi: certbot kor35.ddns.net + timer"
	@echo "  make mirror-renew-ddns-tls ENV=mirror     # sul Pi: rinnovo immediato DDNS"
	@echo "  sudo make install-mirror-noip ENV=mirror  # sul Pi: client No-IP (kor35.ddns.net)"
	@echo "  sudo make mirror-noip-update ENV=mirror   # sul Pi: aggiorna subito (FORCE=1)"
	@echo "  sudo make install-mirror-tunnel ENV=mirror # sul Pi: galleria SSH verso prod"
	@echo "  sudo make mirror-tunnel-up ENV=mirror      # sul Pi: riavvia la galleria"
	@echo "  sudo make install-prod-mirror-tunnel ENV=prod # su prod: vhost mirror.kor35.it"
	@echo "  make mirror-tunnel-pair                     # da dev: installa prod+Pi e avvia"
	@echo "  make mirror-resync-after-event # full DB diagnose + media push + media pull"
	@echo ""
	@echo "Mirror Pi — rete (vedi docs/MIRROR_PI_NETWORK.md):"
	@echo "  Sul Pi (locale):"
	@echo "    make mirror-network-check ENV=mirror"
	@echo "    sudo make mirror-configure ENV=mirror MIRROR_NETWORK_MODE=router"
	@echo "    sudo make mirror-install-network MIRROR_NETWORK_AUTO_BOOT=0"
	@echo "    sudo make mirror-reinstall-units ENV=mirror   # solo unit systemd da repo"
	@echo "    sudo make mirror-ensure-emergency-wifi ENV=mirror   # riaccende Pi_Emergenza"
	@echo "    sudo make mirror-network-mode MIRROR_NETWORK_MODE=event"
	@echo "    sudo make mirror-network-mode MIRROR_NETWORK_MODE=misto   # Omada + Internet console"
	@echo "  Da PC dev (SSH → kor35-mirror, porta 10022):"
	@echo "    make mirror-pi-check"
	@echo "    make mirror-pi-pull"
	@echo "    make mirror-pi-install-network MIRROR_NETWORK_AUTO_BOOT=0"
	@echo "    make mirror-pi-network-mode MIRROR_NETWORK_MODE=router"
	@echo "    make mirror-pi-configure MIRROR_NETWORK_MODE=router   # pull + install + mode + check"
	@echo "    make mirror-pi-update                                 # pull + install (senza cambio mode)"
	@echo "    make mirror-pi-install-noip                         # client No-IP sul Pi"
	@echo "    make mirror-tunnel-pair                             # galleria mirror.kor35.it (prod+Pi)"
	@echo ""
	@echo "Backup:"
	@echo "  make backup-db ENV=prod      # dump DB su file + rotazione (ultimi 10; vedi scripts/backup_db_daily.sh)"
	@echo "  sudo make install-prod-db-backup ENV=prod  # su prod: timer systemd 06:00 + keep 10"
	@echo "  make prod-turn-prepare        # sul droplet via SSH: TURN_AUTH_SECRET + ufw 3478/relay"
	@echo ""
	@echo "Wiki staff (sorgenti docs/wiki/staff/):"
	@echo "  make wiki-staff-sync ENV=dev-home              # sync pagine staff nel DB"
	@echo "  make wiki-staff-sync ENV=dev-home WIKI_STAFF_FORCE=1  # sovrascrive contenuto esistente"
	@echo ""
	@echo "Wiki regolamento carte (sorgenti docs/wiki/carte/):"
	@echo "  make wiki-carte-sync ENV=dev-home              # sync bozza regolamento carte nel DB"
	@echo "  make wiki-carte-sync ENV=dev-home WIKI_CARTE_FORCE=1  # sovrascrive contenuto esistente"
	@echo ""
	@echo "Scommesse — giornate automatiche ogni N giorni (cadenza torneo):"
	@echo "  make scommesse-sync-programmazione ENV=prod     # crea giornate in scadenza"
	@echo "  opzionale: SCOMMESSE_SYNC_MAX=2                # max calendari per sport"
	@echo "  (timer systemd: config/systemd/kor35-scommesse-programmazione.timer)"
	@echo ""
	@echo "Catalogo carte demo:"
	@echo "  make seed-carte-esempio ENV=dev-home              # espansione + 29 carte + keyword"
	@echo "  make seed-carte-esempio ENV=dev-home CARTE_ESEMPIO_FORCE=1  # aggiorna se già presenti"

setup:
	./scripts/setup_wsl_pi_like.sh

env:
	./scripts/use_env_backend.sh --env "$(ENV)"

up:
	@if [ "$(CLEANUP_LEGACY)" = "1" ]; then ./scripts/cleanup_legacy_wsl_stack.sh; fi
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" $(if $(filter 1,$(RECREATE_FRONTEND)),--recreate-frontend,) $(if $(filter 1,$(ALLOW_DB_REINIT)),--allow-db-reinit,)

up-no-build:
	@if [ "$(CLEANUP_LEGACY)" = "1" ]; then ./scripts/cleanup_legacy_wsl_stack.sh; fi
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build $(if $(filter 1,$(RECREATE_FRONTEND)),--recreate-frontend,) $(if $(filter 1,$(ALLOW_DB_REINIT)),--allow-db-reinit,)

up-no-static:
	@if [ "$(CLEANUP_LEGACY)" = "1" ]; then ./scripts/cleanup_legacy_wsl_stack.sh; fi
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --skip-collectstatic $(if $(filter 1,$(RECREATE_FRONTEND)),--recreate-frontend,) $(if $(filter 1,$(ALLOW_DB_REINIT)),--allow-db-reinit,)

down:
	./scripts/down_wsl_pi_like.sh --env "$(ENV)"

down-volumes:
	./scripts/down_wsl_pi_like.sh --env "$(ENV)" --volumes

logs:
	./scripts/logs_wsl_pi_like.sh --env "$(ENV)"

status:
	./scripts/status_wsl_pi_like.sh --env "$(ENV)"

collectstatic:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py collectstatic --noinput

migrate:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py migrate --noinput

makemigrations:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py makemigrations $(MAKEMIGRATIONS_APP)

# Build console pilota (frontend-pilot) → react_build_pilot, ricarica solo nginx.
# In prod/mirror: skip npm (statici da CI), copia placeholder se serve.
restart-fe-pilot:
	@if [ -d "$(CURDIR)/frontend-pilot" ]; then \
		if [ "$(ENV)" = "prod" ] || [ "$(ENV)" = "mirror" ]; then \
			echo "ENV=$(ENV): skip npm pilota (build via CI)."; \
		else \
			cd $(CURDIR)/frontend-pilot && (npm ci || npm install) && npm run build; \
			rm -rf $(CURDIR)/config/docker/nginx-docker/react_build_pilot/*; \
			cp -R $(CURDIR)/frontend-pilot/dist/. $(CURDIR)/config/docker/nginx-docker/react_build_pilot/; \
		fi; \
	else \
		echo "frontend-pilot/ non presente, skip."; \
	fi
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T frontend nginx -s reload 2>/dev/null || true

# Tick motore pilotaggio (one-shot, utile in dev / cron). Per loop continuo lanciare manualmente con --loop.
pilot-tick:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py pilot_tick

# Restart servizio docker dedicato al tick (avvio automatico con make up).
pilot-tick-restart:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml restart pilot_tick

# Worker continuo del tick (resta in foreground: usare tmux/screen o service dedicato).
pilot-tick-loop:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec backend python manage.py pilot_tick --loop --interval 5

# Stop logico: spegne il flag runtime (il worker resta in attesa).
pilot-tick-stop:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py shell -c "from pilotaggio.models import PilotRuntimeConfig; c=PilotRuntimeConfig.get_solo(); c.tick_enabled=False; c.save(update_fields=['tick_enabled','updated_at']); print('tick_enabled=False')"

# Web push alla scadenza timer innesco (one-shot). Loop: servizio compose timer_dispatch.
timer-dispatch:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py dispatch_timer_expiry

timer-dispatch-restart:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml restart timer_dispatch

# Build React → react_build, poi riavvio del servizio nginx (frontend).
# ENV=prod|mirror: non esegue npm sul server (statici da GitHub Actions + rsync); evita EACCES su node_modules e allinea al runbook Docker-first.
restart-fe:
	@if [ "$(ENV)" = "prod" ] || [ "$(ENV)" = "mirror" ]; then \
		./scripts/setup_wsl_pi_like.sh --skip-frontend-build; \
	else \
		./scripts/setup_wsl_pi_like.sh; \
		$(MAKE) card-editor-build ENV="$(ENV)"; \
	fi
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml restart frontend

# Build app separata Card Editor e copia statici in nginx /cardeditor/
card-editor-build:
	@if [ ! -d "$(CURDIR)/apps/card-studio" ]; then \
		echo "apps/card-studio non presente, skip."; \
		exit 0; \
	fi
	cd "$(CURDIR)/apps/card-studio" && (npm ci || npm install) && npm run build
	mkdir -p "$(CURDIR)/config/docker/nginx-docker/react_build/cardeditor"
	find "$(CURDIR)/config/docker/nginx-docker/react_build/cardeditor" -mindepth 1 -delete 2>/dev/null || true
	cp -R "$(CURDIR)/apps/card-studio/dist/." "$(CURDIR)/config/docker/nginx-docker/react_build/cardeditor/"

# Dev server locale Card Editor con proxy verso frontend nginx del profilo
card-editor-dev:
	@TARGET=http://127.0.0.1:8080; \
	if [ "$(ENV)" = "dev-office" ]; then TARGET=http://127.0.0.1:8081; fi; \
	if [ "$(ENV)" = "prod" ]; then TARGET=http://127.0.0.1:8080; fi; \
	echo "Card Editor dev proxy target: $$TARGET"; \
	cd "$(CURDIR)/apps/card-studio" && VITE_API_PROXY_TARGET=$$TARGET npm run dev

# Import massivo dataset MSE (ordine cartelle 1->2->3->4 con overwrite)
import-mse-dataset:
	@if [ -z "$(CAMPAGNA_SLUG)" ]; then \
		echo "Errore: specifica CAMPAGNA_SLUG=<slug>"; \
		exit 1; \
	fi
	mkdir -p "$(CURDIR)/.runtime-state/mse_dataset"
	cp -a "$$HOME/Scaricati/mse/." "$(CURDIR)/.runtime-state/mse_dataset/"
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py import_mse_dataset --campagna-slug "$(CAMPAGNA_SLUG)" --source-root /app/runtime-state/mse_dataset

import-mse-dataset-dry-run:
	@if [ -z "$(CAMPAGNA_SLUG)" ]; then \
		echo "Errore: specifica CAMPAGNA_SLUG=<slug>"; \
		exit 1; \
	fi
	mkdir -p "$(CURDIR)/.runtime-state/mse_dataset"
	cp -a "$$HOME/Scaricati/mse/." "$(CURDIR)/.runtime-state/mse_dataset/"
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py import_mse_dataset --campagna-slug "$(CAMPAGNA_SLUG)" --source-root /app/runtime-state/mse_dataset --dry-run

# Template MSE KOR35 completo (kor35-standard) + refresh layout template già importati
bootstrap-kor35-mse-template:
	@if [ -z "$(CAMPAGNA_SLUG)" ]; then \
		echo "Errore: specifica CAMPAGNA_SLUG=<slug>"; \
		exit 1; \
	fi
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py bootstrap_kor35_mse_template --campagna-slug "$(CAMPAGNA_SLUG)" --set-default --link-expansions --seed-demo $(if $(GIOCO_SLUG),--gioco-slug "$(GIOCO_SLUG)",)

bootstrap-kor35-mse-template-dry-run:
	@if [ -z "$(CAMPAGNA_SLUG)" ]; then \
		echo "Errore: specifica CAMPAGNA_SLUG=<slug>"; \
		exit 1; \
	fi
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py bootstrap_kor35_mse_template --campagna-slug "$(CAMPAGNA_SLUG)" --dry-run $(if $(GIOCO_SLUG),--gioco-slug "$(GIOCO_SLUG)",)

# Riavvia backend + daphne così Gunicorn/Daphne carica le modifiche ai file Python (bind-mount backend).
restart-be:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml restart backend daphne
	@if [ "$(RUN_PIP_INSTALL)" = "1" ]; then \
		cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend sh -lc "python -m pip install -r requirements.txt"; \
	fi
	@if [ "$(RUN_MIGRATIONS)" = "1" ]; then \
		cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py migrate --noinput; \
	fi
	@if [ "$(RUN_COLLECTSTATIC)" = "1" ]; then \
		cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py collectstatic --noinput; \
	fi

# Deploy backend/daphne con rebuild immagini (necessario quando cambiano dipendenze di sistema in Dockerfile).
deploy-be:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml up -d --build backend daphne
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py migrate --noinput
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$(CURDIR)/backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py collectstatic --noinput

restart: restart-fe restart-be

sync-db:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py sync_edge_node --pull-only $(if $(SYNC_SINCE),--since "$(SYNC_SINCE)",)

sync-db-full:
	$(MAKE) sync-db ENV="$(ENV)" SYNC_SINCE="1970-01-01T00:00:00Z"

sync-db-diagnose:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py sync_edge_node --pull-only --diagnose-zodiac $(if $(SYNC_SINCE),--since "$(SYNC_SINCE)",)

sync-db-full-diagnose:
	$(MAKE) sync-db-diagnose ENV="$(ENV)" SYNC_SINCE="1970-01-01T00:00:00Z"

sync-media:
	./scripts/sync_media_pull_wsl_pi_like.sh

sync-media-push:
	./scripts/sync_media_push_wsl_pi_like.sh

# Path ImageField/FileField senza file su disco (default: social/rubriche).
CHECK_MEDIA_PREFIX ?= social/rubriche
CHECK_MEDIA_ALL ?= 0
check-media:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py check_media_integrity \
		--prefix "$(CHECK_MEDIA_PREFIX)" \
		$(if $(filter 1,$(CHECK_MEDIA_ALL)),--all-social,)

DRY_RUN ?= 0
repair-rubriche-media:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py repair_rubriche_media_paths \
		$(if $(filter 1,$(DRY_RUN)),--dry-run,)

sync-certs-to-mirror:
	./scripts/sync_tls_certs_to_mirror.sh $(if $(filter 1,$(WITH_DDNS)),--with-ddns,) $(if $(filter 1,$(DRY_RUN)),--dry-run,)

# Da postazione dev: pull certs da prod + push mirror (SSH a entrambi)
sync-certs-prod-to-mirror:
	./scripts/sync_tls_certs_to_mirror.sh --from-prod $(if $(filter 1,$(WITH_DDNS)),--with-ddns,) $(if $(filter 1,$(DRY_RUN)),--dry-run,)

refresh-prod-docker-tls:
	sudo ./scripts/refresh_prod_docker_tls.sh $(if $(filter 1,$(SYNC_MIRROR)),--sync-mirror,)

install-prod-tls-automation:
	sudo ./scripts/install_prod_tls_automation.sh $(if $(filter 0,$(MIRROR_CERT_SYNC)),--no-mirror-sync,)

mirror-renew-ddns-tls:
	sudo ./scripts/mirror_renew_ddns_tls.sh $(if $(filter 1,$(FORCE)),--force,)

install-mirror-ddns-tls:
	sudo ./scripts/install_mirror_ddns_tls.sh $(if $(filter 1,$(FORCE)),--force-renew,)

install-mirror-noip:
	sudo ./scripts/install_mirror_noip.sh

mirror-noip-update:
	sudo ./scripts/mirror_noip_update.sh $(if $(filter 1,$(FORCE)),--force,)

mirror-pi-install-noip:
	./scripts/mirror_pi_remote.sh install-noip

install-mirror-tunnel:
	sudo ./scripts/install_mirror_tunnel.sh

mirror-tunnel-up:
	sudo systemctl restart kor35-mirror-tunnel.service

mirror-tunnel-status:
	./scripts/mirror_tunnel_status.sh

install-prod-mirror-tunnel:
	sudo ./scripts/install_prod_mirror_tunnel.sh

prod-install-mirror-tunnel:
	./scripts/mirror_tunnel_pair.sh

mirror-tunnel-pair:
	./scripts/mirror_tunnel_pair.sh

mirror-resync-after-event:
	./scripts/mirror_resync_after_event.sh --env "$(ENV)"

mirror-network-check:
	./scripts/mirror_network_check.sh

MIRROR_NETWORK_MODE ?= router
mirror-network-mode:
	sudo ./scripts/mirror_network_apply_mode.sh --mode "$(MIRROR_NETWORK_MODE)"

mirror-install-network:
	sudo ./scripts/install_mirror_network.sh \
	  $(if $(filter 0,$(MIRROR_NETWORK_AUTO_BOOT)),--no-auto-mode,) \
	  $(if $(filter 1,$(MIRROR_NETWORK_AUTO_BOOT)),--auto-mode,)

mirror-reinstall-units:
	sudo ./scripts/mirror_reinstall_systemd_units.sh
	sudo ./scripts/mirror_ensure_emergency_wifi.sh

mirror-ensure-emergency-wifi:
	sudo ./scripts/mirror_ensure_emergency_wifi.sh

mirror-configure:
	sudo MIRROR_NETWORK_MODE="$(MIRROR_NETWORK_MODE)" MIRROR_NETWORK_AUTO_BOOT="$(MIRROR_NETWORK_AUTO_BOOT)" \
	  ./scripts/mirror_configure_network.sh \
	  --mode "$(MIRROR_NETWORK_MODE)" \
	  $(if $(filter 0,$(MIRROR_NETWORK_AUTO_BOOT)),--no-auto-mode,) \
	  $(if $(filter 1,$(MIRROR_NETWORK_AUTO_BOOT)),--auto-mode,)

mirror-ssh-check mirror-pi-check:
	./scripts/mirror_ssh_check.sh

mirror-pi-pull:
	MIRROR_PI_GIT_REF="$(MIRROR_PI_GIT_REF)" ./scripts/mirror_pi_remote.sh pull

mirror-pi-install-network:
	MIRROR_NETWORK_AUTO_BOOT="$(MIRROR_NETWORK_AUTO_BOOT)" \
	  ./scripts/mirror_pi_remote.sh install-network \
	  $(if $(filter 0,$(MIRROR_NETWORK_AUTO_BOOT)),--no-auto-mode,) \
	  $(if $(filter 1,$(MIRROR_NETWORK_AUTO_BOOT)),--auto-mode,)

mirror-pi-network-mode:
	MIRROR_NETWORK_MODE="$(MIRROR_NETWORK_MODE)" \
	  ./scripts/mirror_pi_remote.sh network-mode --mode "$(MIRROR_NETWORK_MODE)"

mirror-pi-configure:
	MIRROR_NETWORK_MODE="$(MIRROR_NETWORK_MODE)" \
	MIRROR_PI_GIT_REF="$(MIRROR_PI_GIT_REF)" \
	MIRROR_NETWORK_AUTO_BOOT="$(MIRROR_NETWORK_AUTO_BOOT)" \
	  ./scripts/mirror_pi_remote.sh configure \
	  --mode "$(MIRROR_NETWORK_MODE)" \
	  $(if $(filter 0,$(MIRROR_NETWORK_AUTO_BOOT)),--no-auto-mode,) \
	  $(if $(filter 1,$(MIRROR_NETWORK_AUTO_BOOT)),--auto-mode,)

mirror-pi-update:
	MIRROR_PI_GIT_REF="$(MIRROR_PI_GIT_REF)" \
	MIRROR_NETWORK_AUTO_BOOT="$(MIRROR_NETWORK_AUTO_BOOT)" \
	  ./scripts/mirror_pi_remote.sh update \
	  $(if $(filter 0,$(MIRROR_NETWORK_AUTO_BOOT)),--no-auto-mode,) \
	  $(if $(filter 1,$(MIRROR_NETWORK_AUTO_BOOT)),--auto-mode,)

WIKI_STAFF_FORCE ?= 0
wiki-staff-sync:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py sync_wiki_staff_ops $(if $(filter 1,$(WIKI_STAFF_FORCE)),--force,)

WIKI_CARTE_FORCE ?= 0
wiki-carte-sync:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py sync_wiki_carte_regolamento $(if $(filter 1,$(WIKI_CARTE_FORCE)),--force,)

cursor-agents-sync:
	./scripts/sync_cursor_agents.sh

SCOMMESSE_SYNC_MAX ?= 1
scommesse-sync-programmazione:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py scommesse_sync_programmazione --max-per-sport $(SCOMMESSE_SYNC_MAX)

COMPONENTI_NAVE_FORCE_COPPIE ?= 0
COMPONENTI_NAVE_SKIP_IF_COMPLETE ?= 1
seed-componenti-nave:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py seed_componenti_nave \
	  $(if $(filter 1,$(COMPONENTI_NAVE_SKIP_IF_COMPLETE)),--skip-if-complete,) \
	  $(if $(filter 1,$(COMPONENTI_NAVE_FORCE_COPPIE)),--force,)

CARTE_ESEMPIO_FORCE ?= 0
CARTE_ESEMPIO_SKIP_IF_COMPLETE ?= 0
CAMPAGNA_SLUG ?=
seed-carte-esempio:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py seed_carte_esempio \
	  $(if $(CAMPAGNA_SLUG),--campagna-slug $(CAMPAGNA_SLUG),) \
	  $(if $(filter 1,$(CARTE_ESEMPIO_SKIP_IF_COMPLETE)),--skip-if-complete,) \
	  $(if $(filter 1,$(CARTE_ESEMPIO_FORCE)),--force,)

CARTE_COMBO_FORCE ?= 0
seed-carte-combo-reliquiario:
	./scripts/up_wsl_pi_like.sh --env "$(ENV)" --no-build --skip-collectstatic
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py seed_carte_combo_reliquiario \
	  $(if $(CAMPAGNA_SLUG),--campagna-slug $(CAMPAGNA_SLUG),) \
	  $(if $(filter 1,$(CARTE_COMBO_FORCE)),--force,)

diagnose-carte:
	cd config/docker && $(COMPOSE_PROJECT_NAME_ARG) KOR35_BACKEND_ENV_FILE="$$(pwd)/../../backend/.env.$(ENV)" docker compose -f compose.base.yml -f compose.$(ENV).yml exec -T backend python manage.py diagnose_carte_collezionabili \
	  $(if $(CAMPAGNA_SLUG),--campagna-slug $(CAMPAGNA_SLUG),) \
	  $(if $(PERSONAGGIO_ID),--personaggio-id $(PERSONAGGIO_ID),)

cleanup-legacy:
	./scripts/cleanup_legacy_wsl_stack.sh

# Dump manuale. Su prod la dir è /var/backups/kor35/db (root:deploy 770 dopo install-prod-db-backup).
# Se vedi Permission denied: sudo ./scripts/install_prod_db_backup.sh  (sistema i permessi)
# oppure: sudo ./scripts/backup_db_daily.sh --env prod
backup-db:
	./scripts/backup_db_daily.sh --env "$(ENV)"

# Su produzione: installa/abilita timer systemd backup DB (06:00, keep=10).
# Opzioni: BACKUP_KEEP=10 BACKUP_CALENDAR='*-*-* 06:00:00' RUN_NOW=1
install-prod-db-backup:
	sudo ./scripts/install_prod_db_backup.sh \
		$(if $(BACKUP_KEEP),--keep $(BACKUP_KEEP),) \
		$(if $(BACKUP_CALENDAR),--calendar "$(BACKUP_CALENDAR)",) \
		$(if $(filter 1,$(RUN_NOW)),--run-now,)

prod-turn-prepare:
	ssh -o BatchMode=yes kor35-prod 'bash -s' < scripts/prepare_prod_turn.sh

# Shell Android Capacitor (PWA nel WebView + bridge nativo FCM/chiamate).
# Richiede Node sul host (non nel container) e Android Studio per build APK.
# CAPACITOR_SERVER_URL opzionale (default https://www.kor35.it).
#
# PATH WINDOWS BLOCCATO (non cambiare senza richiesta esplicita utente):
#   make android-sync WIN=1
#   Apri SEMPRE e SOLO: C:\dev\kor35-app\android
# Contiene root Gradle self-contained (capacitor-plugins vendored).
# Non usare C:\dev\kor35-android né C:\dev\kor35-app (parent).
WIN ?= 0
# Contenitore sync. La cartella Studio è sempre $(WIN_ANDROID_DIR)/android
WIN_ANDROID_DIR ?= C:/dev/kor35-app

# Percorso consigliato: un solo comando, una sola copia del progetto, nessuno Studio.
# Installa l'SDK in ~/android-sdk se manca e copia l'APK in C:\dev\kor35-apk (WSL).
RELEASE ?= 0

android-apk:
	RELEASE="$(RELEASE)" ./scripts/android_build_apk.sh

android-sync:
	cd frontend && (npm ci || npm install) && npm run cap:sync
	./scripts/pin_android_agp.sh
	@if [ "$(WIN)" = "1" ]; then \
		echo "WIN=1 → sync Windows; apri $(WIN_ANDROID_DIR)/android"; \
		WIN_ANDROID_DIR="$(WIN_ANDROID_DIR)" ./scripts/android_sync_to_windows.sh; \
	else \
		echo "Da WSL + Android Studio Windows: make android-sync WIN=1"; \
		echo "Poi apri SEMPRE: C:\\dev\\kor35-app\\android"; \
	fi

android-open:
	@if [ "$(WIN)" = "1" ]; then \
		echo ""; \
		echo "=============================================="; \
		echo " PATH UNICO (bloccato) — apri SOLO:"; \
		echo "   C:\\dev\\kor35-app\\android"; \
		echo "=============================================="; \
		echo "NON aprire C:\\dev\\kor35-android né C:\\dev\\kor35-app (parent)"; \
	else \
		cd frontend && npx cap open android; \
	fi

android-path:
	@echo "C:\\dev\\kor35-app\\android"

# Studio non ritenta l'import se il precedente è fallito: butta .idea/.gradle/build.
android-reset-studio:
	@if [ "$(WIN)" != "1" ]; then \
		echo "Usa: make android-reset-studio WIN=1"; exit 1; \
	fi
	@echo "Chiudi il progetto in Android Studio prima di procedere (File -> Close Project)."
	ANDROID_RESET_STUDIO=1 WIN_ANDROID_DIR="$(WIN_ANDROID_DIR)" ./scripts/android_sync_to_windows.sh
	@echo ""
	@echo "Ora in Android Studio: Open -> C:\\dev\\kor35-app\\android -> Trust Project"

# Verifica layout Windows: …/android completo (Gradle + SDK + cordova).
android-doctor:
	@WIN_ANDROID_DIR="$(WIN_ANDROID_DIR)" bash -c ' \
	  root="$${WIN_ANDROID_DIR:-C:/dev/kor35-app}"; \
	  open="$${root%/}/android"; \
	  to_linux() { \
	    case "$$1" in \
	      [A-Za-z]:/*|[A-Za-z]:\\*) \
	        d=$$(echo "$${1:0:1}" | tr A-Z a-z); \
	        rest="$${1:2}"; rest="$${rest//\\//}"; \
	        echo "/mnt/$$d/$$rest" ;; \
	      *) echo "" ;; \
	    esac; \
	  }; \
	  ol=$$(to_linux "$$open"); \
	  echo "Progetto: $$open"; \
	  ok=1; \
	  for f in settings.gradle build.gradle gradlew.bat app/build.gradle \
	           capacitor.settings.gradle \
	           capacitor-plugins/capacitor-status-bar/build.gradle \
	           capacitor-cordova-android-plugins/cordova.variables.gradle \
	           local.properties; do \
	    if [[ ! -f "$$ol/$$f" ]]; then echo "MANCA: $$f"; ok=0; else echo "OK: $$f"; fi; \
	  done; \
	  if [[ -f "$$ol/local.properties" ]] && ! grep -q "^sdk.dir=" "$$ol/local.properties"; then \
	    echo "MANCA: sdk.dir in local.properties"; ok=0; \
	  fi; \
	  if [[ -f "$$ol/app/google-services.json" ]]; then echo "OK: google-services.json"; \
	  else echo "NOTA: google-services.json assente (push FCM off)"; fi; \
	  agp=$$(grep -hoE "com.android.tools.build:gradle:[0-9.]+" "$$ol/build.gradle" 2>/dev/null | sort -u); \
	  agp_all=$$(grep -rhoE "com.android.tools.build:gradle:[0-9.]+" "$$ol" 2>/dev/null | sort -u | tr "\n" " "); \
	  if [[ $$(echo "$$agp_all" | wc -w) -gt 1 ]]; then \
	    echo "MANCA: AGP allineato (trovati: $$agp_all) -> No matching variant"; ok=0; \
	  else echo "OK: AGP unico ($$agp)"; fi; \
	  if [[ "$$ok" -eq 1 ]]; then echo "DOCTOR OK — Studio deve mostrare il device selector"; \
	  else echo "DOCTOR FAIL — rilancia: make android-sync WIN=1"; exit 1; fi'

