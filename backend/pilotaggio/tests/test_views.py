"""
Test integrazione viste pilotaggio: login QR pilota, start/state/command.
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from personaggi.campaigns import get_or_create_base_campaign
from personaggi.models import (
    A_vista,
    CAMPAGNA_ROLE_STAFFER,
    CampagnaUtente,
    Era,
    Manifesto,
    Personaggio,
    PersonaggioStatisticaBase,
    Prefettura,
    QrCode,
    Statistica,
)
from pilotaggio.models import (
    EventoNave,
    PercorsoVolo,
    PilotConsoleToken,
    PilotRuntimeConfig,
    SequenzaVolo,
    SessioneVolo,
    SottosistemaNave,
    StatoSottosistemaSessione,
    SESSIONE_STATO_ARRIVATA,
    SESSIONE_STATO_CRASHED,
    SESSIONE_STATO_DECOLLO,
    SESSIONE_STATO_IDLE,
    SESSIONE_STATO_VOLO,
    SEQUENZA_DECOLLO,
)


def _abilita_login_console():
    cfg = PilotRuntimeConfig.get_solo()
    cfg.login_required_console = True
    cfg.save(update_fields=["login_required_console", "updated_at"])


def _promuovi_staff_campagna(user):
    campagna = get_or_create_base_campaign()
    CampagnaUtente.objects.update_or_create(
        campagna=campagna,
        user=user,
        defaults={"ruolo": CAMPAGNA_ROLE_STAFFER, "attivo": True},
    )


def _crea_pilota_con_0pi(nome="Pilota", valore_0pi=2):
    """Crea utente, personaggio e PersonaggioStatisticaBase per 0PI."""
    user = User.objects.create_user(username=f"u_{nome}", password="x")
    pg = Personaggio.objects.create(nome=nome, proprietario=user)
    stat, _ = Statistica.objects.update_or_create(
        sigla="0PI",
        defaults={"nome": "Pilotaggio", "parametro": "pilotaggio"},
    )
    PersonaggioStatisticaBase.objects.update_or_create(
        personaggio=pg, statistica=stat, defaults={"valore_base": valore_0pi}
    )
    if hasattr(pg, "_punteggi_base_cache"):
        del pg._punteggi_base_cache
    return user, pg


def _crea_qr_per_personaggio(pg):
    qr = QrCode.objects.create()
    qr.vista_id = pg.inventario_ptr_id
    qr.save()
    return qr


class QrLoginTests(TestCase):
    def setUp(self):
        _abilita_login_console()

    def test_login_ok_con_0pi(self):
        user, pg = _crea_pilota_con_0pi(valore_0pi=1)
        qr = _crea_qr_per_personaggio(pg)
        client = APIClient()
        res = client.post("/api/pilot/auth/qr-login/", {"qr_id": qr.id}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        data = res.json()
        self.assertIn("token", data)
        self.assertEqual(data["pilota"]["id"], pg.pk)

    def test_login_negato_senza_0pi(self):
        user, pg = _crea_pilota_con_0pi(valore_0pi=0)
        qr = _crea_qr_per_personaggio(pg)
        client = APIClient()
        res = client.post("/api/pilot/auth/qr-login/", {"qr_id": qr.id}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_login_qr_inesistente(self):
        client = APIClient()
        res = client.post("/api/pilot/auth/qr-login/", {"qr_id": "ZZZ"}, format="json")
        self.assertEqual(res.status_code, 404)


class SessioneEndToEndTests(TestCase):
    def setUp(self):
        self.user, self.pg = _crea_pilota_con_0pi(valore_0pi=1)
        self.qr = _crea_qr_per_personaggio(self.pg)
        self.token = PilotConsoleToken.objects.create(
            pilota=self.pg, token=PilotConsoleToken.genera_token()
        )
        self.client_api = APIClient()
        self.client_api.credentials(HTTP_AUTHORIZATION=f"PilotToken {self.token.token}")

        era = Era.objects.create(nome="E1", abbreviazione="E1")
        self.partenza = Prefettura.objects.create(era=era, nome="P1")
        self.arrivo = Prefettura.objects.create(era=era, nome="P2")
        self.percorso = PercorsoVolo.objects.create(
            partenza="P1",
            arrivo="P2",
            distanza_minima=400,
            distanza_massima=400,
        )

        SequenzaVolo.objects.create(
            tipo=SEQUENZA_DECOLLO, codici=["A12"], attiva=True
        )
        EventoNave.objects.create(
            nome="Brecca", descrizione="Sigilla.",
            codice_soluzione_esatta="B23",
            durata_base_secondi=20,
            peso_random=10,
        )

    def test_state_iniziale(self):
        res = self.client_api.get("/api/pilot/session/state/")
        self.assertEqual(res.status_code, 200, res.content)

    def test_state_espone_sessione_terminata_per_schermata_finale(self):
        sessione = SessioneVolo.objects.create(
            pilota=self.pg,
            prefettura_partenza=self.partenza,
            prefettura_arrivo=self.arrivo,
            stato=SESSIONE_STATO_CRASHED,
            defcon=6,
            durata_pianificata_secondi=600,
            crash_reason="defcon_overflow",
            ended_at=timezone.now(),
        )
        res = self.client_api.get("/api/pilot/session/state/")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertIsNotNone(body.get("sessione"))
        self.assertEqual(body["sessione"]["id"], str(sessione.pk))
        self.assertEqual(body["sessione"]["stato"], SESSIONE_STATO_CRASHED)
        self.assertEqual(body["sessione"]["crash_reason"], "defcon_overflow")

    def test_reset_dopo_crash_torna_idle(self):
        SessioneVolo.objects.create(
            pilota=self.pg,
            prefettura_partenza=self.partenza,
            prefettura_arrivo=self.arrivo,
            stato=SESSIONE_STATO_CRASHED,
            defcon=6,
            durata_pianificata_secondi=600,
            crash_reason="catastrophic_event",
            ended_at=timezone.now(),
        )
        res = self.client_api.post("/api/pilot/session/reset/", {}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual(body["sessione"]["stato"], SESSIONE_STATO_IDLE)

        res_state = self.client_api.get("/api/pilot/session/state/")
        self.assertEqual(res_state.status_code, 200, res_state.content)
        self.assertEqual(res_state.json()["sessione"]["stato"], SESSIONE_STATO_IDLE)

    def test_logout_dopo_crash_prossimo_state_idle(self):
        SessioneVolo.objects.create(
            pilota=self.pg,
            prefettura_partenza=self.partenza,
            prefettura_arrivo=self.arrivo,
            stato=SESSIONE_STATO_CRASHED,
            defcon=6,
            durata_pianificata_secondi=600,
            crash_reason="catastrophic_event",
            ended_at=timezone.now(),
        )
        res = self.client_api.post("/api/pilot/auth/logout/", {}, format="json")
        self.assertEqual(res.status_code, 200, res.content)

        nuovo_token = PilotConsoleToken.objects.create(
            pilota=self.pg, token=PilotConsoleToken.genera_token()
        )
        client2 = APIClient()
        client2.credentials(HTTP_AUTHORIZATION=f"PilotToken {nuovo_token.token}")
        res_state = client2.get("/api/pilot/session/state/")
        self.assertEqual(res_state.status_code, 200, res_state.content)
        self.assertEqual(res_state.json()["sessione"]["stato"], SESSIONE_STATO_IDLE)

    def test_start_passa_a_volo_pre_decollo(self):
        res = self.client_api.post(
            "/api/pilot/session/start/",
            {"percorso_id": str(self.percorso.pk)},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual(body["sessione"]["stato"], SESSIONE_STATO_VOLO)
        self.assertFalse(body["decollo_effettuato"])

    def test_command_esegue_sequenza_decollo(self):
        self.client_api.post(
            "/api/pilot/session/start/",
            {"percorso_id": str(self.percorso.pk)},
            format="json",
        )
        res = self.client_api.post(
            "/api/pilot/session/command/", {"codice": "A12"}, format="json"
        )
        self.assertEqual(res.status_code, 410, res.content)
        self.assertIn("regolazione energetica", res.json()["error"])

    def test_secondo_pilota_vede_stessa_sessione_nave(self):
        """Una nave: il pilota B vede la missione avviata dal pilota A."""
        _, pilota_b = _crea_pilota_con_0pi(nome="PilotaB", valore_0pi=1)
        token_b = PilotConsoleToken.objects.create(
            pilota=pilota_b, token=PilotConsoleToken.genera_token()
        )
        client_b = APIClient()
        client_b.credentials(HTTP_AUTHORIZATION=f"PilotToken {token_b.token}")

        res_a = self.client_api.post(
            "/api/pilot/session/start/",
            {"percorso_id": str(self.percorso.pk)},
            format="json",
        )
        self.assertEqual(res_a.status_code, 200, res_a.content)
        sessione_id = res_a.json()["sessione"]["id"]

        res_b = client_b.get("/api/pilot/session/state/")
        self.assertEqual(res_b.status_code, 200, res_b.content)
        self.assertEqual(res_b.json()["sessione"]["id"], sessione_id)
        self.assertEqual(res_b.json()["sessione"]["stato"], SESSIONE_STATO_VOLO)

    def test_risorse_energia_persistono_tra_voli(self):
        """Carburante e batterie non si azzerano al nuovo volo."""
        sessione = SessioneVolo.objects.create(
            pilota=self.pg,
            prefettura_partenza=self.partenza,
            prefettura_arrivo=self.arrivo,
            stato=SESSIONE_STATO_ARRIVATA,
            durata_pianificata_secondi=600,
            carburante_massimo=1000.0,
            carburante_attuale=120.0,
            storage_energia_massimo=500.0,
            storage_energia_attuale=80.0,
            ended_at=timezone.now(),
        )
        res = self.client_api.post(
            "/api/pilot/session/start/",
            {"percorso_id": str(self.percorso.pk)},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual(body["energia"]["carburante_attuale"], 120.0)
        self.assertEqual(body["energia"]["storage_attuale"], 80.0)
        self.assertNotEqual(body["sessione"]["id"], str(sessione.pk))

    def test_start_senza_percorso(self):
        res = self.client_api.post("/api/pilot/session/start/", {}, format="json")
        self.assertEqual(res.status_code, 400, res.content)

    def test_start_percorso_spento_rifiutato(self):
        spento = PercorsoVolo.objects.create(
            partenza="Alpha",
            arrivo="Spento",
            distanza_minima=10,
            distanza_massima=20,
            attivo=False,
        )
        res = self.client_api.post(
            "/api/pilot/session/start/",
            {"percorso_id": str(spento.pk)},
            format="json",
        )
        self.assertEqual(res.status_code, 400, res.content)

    def test_start_estrae_distanza_nel_range(self):
        from unittest.mock import patch

        variabile = PercorsoVolo.objects.create(
            partenza="Alpha",
            arrivo="Beta",
            distanza_minima=10,
            distanza_massima=20,
        )
        with patch("pilotaggio.engine.random.randint", return_value=17):
            res = self.client_api.post(
                "/api/pilot/session/start/",
                {"percorso_id": str(variabile.pk)},
                format="json",
            )
        self.assertEqual(res.status_code, 200, res.content)
        sessione = res.json()["sessione"]
        self.assertEqual(sessione["distanza_target"], 17.0)
        self.assertEqual(sessione["percorso_nome"], "Alpha → Beta")
        self.assertEqual(sessione["percorso"], str(variabile.pk))


@override_settings(PILOT_CONSOLE_ENABLED=True)
class TicketLoginFlowTests(TestCase):
    def setUp(self):
        _abilita_login_console()
        self.user, self.pg = _crea_pilota_con_0pi(nome="PilotaTicket", valore_0pi=2)
        self.console_client = APIClient()
        self.phone_client = APIClient()
        self.phone_client.force_authenticate(user=self.user)

    def test_ticket_login_inverso_ok(self):
        create = self.console_client.post("/api/pilot/auth/console-ticket/", {}, format="json")
        self.assertEqual(create.status_code, 201, create.content)
        payload = create.json()
        ticket_id = payload["ticket_id"]
        codice = payload["codice"]

        claim = self.phone_client.get(
            f"/api/pilot/auth/console-ticket/{ticket_id}/claim/?c={codice}"
        )
        self.assertEqual(claim.status_code, 200, claim.content)

        status_res = self.console_client.get(
            f"/api/pilot/auth/console-ticket/{ticket_id}/status/?c={codice}"
        )
        self.assertEqual(status_res.status_code, 200, status_res.content)
        body = status_res.json()
        self.assertEqual(body["status"], "authorized")
        self.assertIn("token", body)


class StaffSottosistemaAssociaQrTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="staff_pilot", password="x", is_staff=True
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.staff)
        _promuovi_staff_campagna(self.staff)
        self.sottos = SottosistemaNave.objects.create(codice="W", nome="Propulsione test")
        self.qr = QrCode.objects.create()

    def test_associa_qr_senza_vista_crea_manifesto(self):
        url = f"/api/pilot/staff/sottosistemi/{self.sottos.id}/associa-qr/"
        res = self.client.post(url, {"qr_id": self.qr.id}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.sottos.refresh_from_db()
        self.assertIsNotNone(self.sottos.a_vista_id)
        self.qr.refresh_from_db()
        self.assertEqual(self.qr.vista_id, self.sottos.a_vista_id)
        self.assertTrue(
            Manifesto.objects.filter(pk=self.sottos.a_vista_id).exists()
        )

    def test_associa_qr_già_legato_a_vista(self):
        m = Manifesto.objects.create(nome="M1", testo="")
        self.qr.vista = m
        self.qr.save()
        url = f"/api/pilot/staff/sottosistemi/{self.sottos.id}/associa-qr/"
        res = self.client.post(url, {"qr_id": self.qr.id}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.sottos.refresh_from_db()
        self.assertEqual(self.sottos.a_vista_id, m.pk)

    def test_vista_occupata_da_altro_sottosistema(self):
        m = Manifesto.objects.create(nome="M2", testo="")
        self.qr.vista = m
        self.qr.save()
        altro = SottosistemaNave.objects.create(codice="Z", nome="Altro")
        altro.a_vista = m
        altro.save()
        url = f"/api/pilot/staff/sottosistemi/{self.sottos.id}/associa-qr/"
        res = self.client.post(url, {"qr_id": self.qr.id}, format="json")
        self.assertEqual(res.status_code, 400, res.content)
        self.sottos.refresh_from_db()
        self.assertIsNone(self.sottos.a_vista_id)


class StaffSessioneLiveTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="staff_live", password="x", is_staff=True
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.staff)
        _promuovi_staff_campagna(self.staff)
        self.pilota_user, self.pilota = _crea_pilota_con_0pi(nome="PilotaLive", valore_0pi=1)
        self.sottos = SottosistemaNave.objects.create(
            codice="V", nome="LiveTest", attivo=True
        )
        self.sessione = SessioneVolo.objects.create(
            pilota=self.pilota,
            stato=SESSIONE_STATO_VOLO,
            defcon=0,
            distanza_percorsa=100.0,
            decollo_completato_at=timezone.now(),
            durata_pianificata_secondi=600,
            started_at=timezone.now(),
        )
        StatoSottosistemaSessione.objects.create(
            sessione=self.sessione,
            sottosistema=self.sottos,
            online=True,
            livello_attuale=3,
            livello_target=3,
        )

    def test_sessione_live_get(self):
        res = self.client.get("/api/pilot/staff/sessione-live/")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertTrue(body["decollo_effettuato"])
        self.assertEqual(body["sessione"]["stato"], SESSIONE_STATO_VOLO)
        self.assertGreaterEqual(len(body["sottosistemi"]), 1)

    def test_staff_guasta_e_ripara(self):
        res = self.client.post(
            "/api/pilot/staff/sessione-live/sottosistema/",
            {"sottosistema_id": str(self.sottos.pk), "azione": "guasto"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        stato = StatoSottosistemaSessione.objects.get(
            sessione=self.sessione, sottosistema=self.sottos
        )
        self.assertFalse(stato.online)

        res2 = self.client.post(
            "/api/pilot/staff/sessione-live/sottosistema/",
            {"sottosistema_id": str(self.sottos.pk), "azione": "ripara"},
            format="json",
        )
        self.assertEqual(res2.status_code, 200, res2.content)
        stato.refresh_from_db()
        self.assertTrue(stato.online)
        self.assertEqual(stato.livello_attuale, 3)

    def test_sessione_live_idle(self):
        self.sessione.stato = SESSIONE_STATO_IDLE
        self.sessione.decollo_completato_at = None
        self.sessione.save(update_fields=["stato", "decollo_completato_at", "updated_at"])
        res = self.client.get("/api/pilot/staff/sessione-live/")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual(body["sessione"]["stato"], SESSIONE_STATO_IDLE)
        self.assertFalse(body["decollo_effettuato"])

    def test_anteprima_e_pulisci_sessioni_orfane(self):
        orfana = SessioneVolo.objects.create(
            pilota=self.pilota,
            stato=SESSIONE_STATO_VOLO,
            defcon=0,
            durata_pianificata_secondi=600,
            started_at=timezone.now(),
        )
        res_get = self.client.get("/api/pilot/staff/sessioni-orfane/")
        self.assertEqual(res_get.status_code, 200, res_get.content)
        self.assertEqual(res_get.json()["totale_orfane"], 1)

        res_post = self.client.post(
            "/api/pilot/staff/sessioni-orfane/",
            {},
            format="json",
        )
        self.assertEqual(res_post.status_code, 200, res_post.content)
        body = res_post.json()
        self.assertEqual(body["totale_chiuse"], 1)
        self.assertEqual(body["orfane_rimanenti"], 0)

        orfana.refresh_from_db()
        self.sessione.refresh_from_db()
        self.assertEqual(self.sessione.stato, SESSIONE_STATO_ARRIVATA)
        self.assertEqual(orfana.stato, SESSIONE_STATO_VOLO)

    def test_takeoff_flow(self):
        from pilotaggio.models import PilotConsoleToken

        self.sessione.decollo_completato_at = None
        self.sessione.save(update_fields=["decollo_completato_at", "updated_at"])
        token = PilotConsoleToken.objects.create(
            pilota=self.pilota, token=PilotConsoleToken.genera_token()
        )
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"PilotToken {token.token}")
        res = client.post("/api/pilot/session/takeoff/", {}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIn("announcement", res.json())
        res2 = client.post("/api/pilot/session/takeoff/complete/", {}, format="json")
        self.assertEqual(res2.status_code, 200, res2.content)
        self.assertTrue(res2.json()["decollo_effettuato"])


class StaffSerbatoioCarburanteTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="staff_fuel", password="x", is_staff=True
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.staff)
        _promuovi_staff_campagna(self.staff)
        _, self.pilota = _crea_pilota_con_0pi(nome="PilotaFuel", valore_0pi=1)
        self.serbatoio = SottosistemaNave.objects.create(
            codice="U",
            nome="Serbatoio Test",
            tipo="serbatoio",
            capacita_carburante=50000.0,
            attivo=True,
        )
        self.altro = SottosistemaNave.objects.create(
            codice="Z", nome="Non serbatoio", tipo="standard", attivo=True
        )
        self.sessione = SessioneVolo.objects.create(
            pilota=self.pilota,
            stato=SESSIONE_STATO_IDLE,
            carburante_attuale=1200.0,
            carburante_massimo=1000.0,
        )

    def test_get_carburante_sessione(self):
        url = f"/api/pilot/staff/sottosistemi/{self.serbatoio.pk}/carburante-sessione/"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertTrue(body["sessione_attiva"])
        self.assertEqual(body["carburante_attuale"], 1200.0)
        self.assertEqual(body["carburante_massimo"], 50000.0)

    def test_post_imposta_carburante(self):
        url = f"/api/pilot/staff/sottosistemi/{self.serbatoio.pk}/carburante-sessione/"
        res = self.client.post(url, {"carburante_attuale": 42000}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.sessione.refresh_from_db()
        self.assertEqual(self.sessione.carburante_attuale, 42000.0)
        self.assertEqual(self.sessione.carburante_massimo, 50000.0)

    def test_post_riempi(self):
        url = f"/api/pilot/staff/sottosistemi/{self.serbatoio.pk}/carburante-sessione/"
        res = self.client.post(url, {"riempi": True}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.sessione.refresh_from_db()
        self.assertEqual(self.sessione.carburante_attuale, 50000.0)

    def test_rifiuta_non_serbatoio(self):
        url = f"/api/pilot/staff/sottosistemi/{self.altro.pk}/carburante-sessione/"
        res = self.client.post(url, {"riempi": True}, format="json")
        self.assertEqual(res.status_code, 400, res.content)


class StaffBatteriaStorageTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="staff_batt", password="x", is_staff=True
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.staff)
        _, self.pilota = _crea_pilota_con_0pi(nome="PilotaBatt", valore_0pi=1)
        self.batteria = SottosistemaNave.objects.create(
            codice="B",
            nome="Batterie emergenza",
            tipo="batteria",
            capacita_storage=800.0,
            attivo=True,
        )
        self.altro = SottosistemaNave.objects.create(
            codice="Z", nome="Non batteria", tipo="standard", attivo=True
        )
        self.sessione = SessioneVolo.objects.create(
            pilota=self.pilota,
            stato=SESSIONE_STATO_IDLE,
            storage_energia_attuale=40.0,
            storage_energia_massimo=100.0,
        )

    def test_get_storage_sessione(self):
        url = f"/api/pilot/staff/sottosistemi/{self.batteria.pk}/storage-sessione/"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertTrue(body["sessione_attiva"])
        self.assertEqual(body["storage_attuale"], 40.0)
        self.assertEqual(body["storage_massimo"], 800.0)

    def test_post_imposta_storage(self):
        url = f"/api/pilot/staff/sottosistemi/{self.batteria.pk}/storage-sessione/"
        res = self.client.post(url, {"storage_attuale": 250}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.sessione.refresh_from_db()
        self.assertEqual(self.sessione.storage_energia_attuale, 250.0)
        self.assertEqual(self.sessione.storage_energia_massimo, 800.0)

    def test_post_riempi(self):
        url = f"/api/pilot/staff/sottosistemi/{self.batteria.pk}/storage-sessione/"
        res = self.client.post(url, {"riempi": True}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.sessione.refresh_from_db()
        self.assertEqual(self.sessione.storage_energia_attuale, 800.0)

    def test_rifiuta_non_batteria(self):
        url = f"/api/pilot/staff/sottosistemi/{self.altro.pk}/storage-sessione/"
        res = self.client.post(url, {"riempi": True}, format="json")
        self.assertEqual(res.status_code, 400, res.content)

