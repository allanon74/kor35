from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from gestione_plot.models import (
    AdesionePastiInGame,
    Evento,
    EventoPastoInGame,
    IscrizioneEventoPagamento,
)
from gestione_plot.pasti_in_game import (
    DISCLAIMER_PASTI_IN_GAME,
    link_raccolta_con_quota,
    normalizza_link_raccolta_paypal,
)
from personaggi.models import (
    CAMPAGNA_ROLE_MASTER,
    Campagna,
    CampagnaUtente,
    Personaggio,
)

User = get_user_model()


class LinkRaccoltaPaypalTests(SimpleTestCase):
    def test_paypal_me_prende_la_quota(self):
        self.assertEqual(
            normalizza_link_raccolta_paypal("paypal.me/CuocoPasti/5EUR"),
            "https://paypal.me/CuocoPasti",
        )
        self.assertEqual(
            link_raccolta_con_quota("https://paypal.me/CuocoPasti", "20.50"),
            "https://paypal.me/CuocoPasti/20.50EUR",
        )

    def test_pool_resta_senza_importo_nel_link(self):
        pool = "https://www.paypal.com/pools/c/abc123"
        self.assertEqual(link_raccolta_con_quota(pool, "8.50"), pool)

    def test_rifiuta_link_che_non_e_paypal(self):
        with self.assertRaises(ValueError):
            normalizza_link_raccolta_paypal("https://evil.example/paypal.me/Cuoco")


class PastiInGameApiTests(APITestCase):
    def setUp(self):
        self.campagna = Campagna.objects.create(slug="pasti-in-game", nome="Pasti", attiva=True)
        self.master = User.objects.create_user(username="master_pasti", password="x")
        self.giocatore = User.objects.create_user(
            username="giocatore_pasti",
            password="x",
            first_name="Ada",
            last_name="Lovelace",
        )
        self.estraneo = User.objects.create_user(username="estraneo_pasti", password="x")
        CampagnaUtente.objects.create(
            campagna=self.campagna,
            user=self.master,
            ruolo=CAMPAGNA_ROLE_MASTER,
            attivo=True,
        )
        now = timezone.now()
        self.evento = Evento.objects.create(
            titolo="Bosco",
            data_inizio=now,
            data_fine=now + timedelta(days=4),
            pasti_in_game_attivi=True,
            pasti_in_game_testo="<p>Cucina alle 13.</p>",
        )
        self.evento.staff_assegnato.add(self.master)
        self.pg = Personaggio.objects.create(
            nome="Ada PG",
            proprietario=self.giocatore,
            campagna=self.campagna,
        )
        self.evento.partecipanti.add(self.pg)
        self.pranzo = EventoPastoInGame.objects.create(
            evento=self.evento,
            nome="Pranzo sabato",
            costo_euro=Decimal("8.50"),
            ordine=0,
        )
        self.cena = EventoPastoInGame.objects.create(
            evento=self.evento,
            nome="Cena sabato",
            costo_euro=Decimal("12.00"),
            ordine=1,
        )

    def _auth(self, user, method, url, data=None):
        self.client.force_authenticate(user=user)
        kwargs = {"format": "json", "HTTP_X_CAMPAGNA": self.campagna.slug}
        if data is not None:
            kwargs["data"] = data
        return getattr(self.client, method)(url, **kwargs)

    def test_iscritto_vede_pasti_e_disclaimer(self):
        resp = self._auth(self.giocatore, "get", "/api/plot/pasti-in-game/mie/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["disclaimer"], DISCLAIMER_PASTI_IN_GAME)
        self.assertIn("contaminazioni crociate", resp.data["disclaimer"])
        self.assertEqual(len(resp.data["eventi"]), 1)
        row = resp.data["eventi"][0]
        self.assertEqual(row["titolo"], "Bosco")
        self.assertEqual(len(row["pasti"]), 2)
        self.assertIsNone(row["adesione"])

    def test_non_iscritto_non_vede_levento(self):
        resp = self._auth(self.estraneo, "get", "/api/plot/pasti-in-game/mie/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["eventi"], [])

    def test_evento_passato_nascosto(self):
        self.evento.data_fine = timezone.now() - timedelta(days=3)
        self.evento.save(update_fields=["data_fine"])
        resp = self._auth(self.giocatore, "get", "/api/plot/pasti-in-game/mie/")
        self.assertEqual(resp.data["eventi"], [])

    def test_salva_aggiorna_e_annulla(self):
        payload = {
            "evento_id": self.evento.id,
            "pasto_sync_ids": [str(self.pranzo.sync_id), str(self.cena.sync_id)],
            "metodo_pagamento": "CONTANTI",
            "note": "Intolleranza al lattosio",
        }
        resp = self._auth(self.giocatore, "post", "/api/plot/pasti-in-game/adesione/", payload)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["adesione"]["metodo_pagamento"], "CONTANTI")
        self.assertEqual(resp.data["adesione"]["note"], "Intolleranza al lattosio")
        self.assertEqual(resp.data["adesione"]["totale_euro"], "20.50")
        self.assertEqual(AdesionePastiInGame.objects.filter(evento=self.evento).count(), 1)

        resp = self._auth(
            self.giocatore,
            "post",
            "/api/plot/pasti-in-game/adesione/",
            {
                "evento_id": self.evento.id,
                "pasto_sync_ids": [str(self.pranzo.sync_id)],
                "metodo_pagamento": "ALTRO",
                "metodo_altro": "Bonifico al cuoco",
                "note": "Anche senza glutine",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["adesione"]["pasto_sync_ids"], [str(self.pranzo.sync_id)])
        self.assertEqual(resp.data["adesione"]["metodo_altro"], "Bonifico al cuoco")
        self.assertEqual(AdesionePastiInGame.objects.get(evento=self.evento).scelte.count(), 1)

        staff = self._auth(
            self.master,
            "get",
            f"/api/plot/api/eventi/{self.evento.id}/pasti-adesioni/",
        )
        self.assertEqual(staff.status_code, status.HTTP_200_OK)
        self.assertEqual(staff.data["n_adesioni"], 1)
        riga = staff.data["adesioni"][0]
        self.assertEqual(riga["utente_nome"], "Ada Lovelace")
        self.assertEqual(riga["personaggi"], ["Ada PG"])
        self.assertEqual(riga["metodo_pagamento_label"], "Altro")
        self.assertEqual(riga["metodo_altro"], "Bonifico al cuoco")
        self.assertEqual(riga["note"], "Anche senza glutine")
        self.assertEqual(riga["pasti"][0]["nome"], "Pranzo sabato")
        pranzo = next(p for p in staff.data["pasti"] if p["nome"] == "Pranzo sabato")
        self.assertEqual(pranzo["n_adesioni"], 1)

        vietato = self._auth(
            self.giocatore,
            "get",
            f"/api/plot/api/eventi/{self.evento.id}/pasti-adesioni/",
        )
        self.assertEqual(vietato.status_code, status.HTTP_403_FORBIDDEN)

        annulla = self._auth(
            self.giocatore,
            "delete",
            f"/api/plot/pasti-in-game/adesione/annulla/?evento_id={self.evento.id}",
        )
        self.assertEqual(annulla.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(AdesionePastiInGame.objects.filter(evento=self.evento).exists())

    def test_altro_senza_testo_e_pasto_sconosciuto(self):
        resp = self._auth(
            self.giocatore,
            "post",
            "/api/plot/pasti-in-game/adesione/",
            {
                "evento_id": self.evento.id,
                "pasto_sync_ids": [str(self.pranzo.sync_id)],
                "metodo_pagamento": "ALTRO",
                "metodo_altro": "  ",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Altro", resp.data["detail"])

        resp = self._auth(
            self.estraneo,
            "post",
            "/api/plot/pasti-in-game/adesione/",
            {
                "evento_id": self.evento.id,
                "pasto_sync_ids": [str(self.pranzo.sync_id)],
                "metodo_pagamento": "PAYPAL",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_iscrizione_paypal_basta_per_aderire(self):
        self.evento.partecipanti.clear()
        IscrizioneEventoPagamento.objects.create(
            evento=self.evento,
            personaggio=self.pg,
            utente=self.giocatore,
            paypal_order_id="ORDER-PASTI-1",
            stato=IscrizioneEventoPagamento.Stato.CAPTURED,
            importo_euro=Decimal("45.00"),
        )
        resp = self._auth(self.giocatore, "get", "/api/plot/pasti-in-game/mie/")
        self.assertEqual(len(resp.data["eventi"]), 1)

    def test_editor_disattiva_pasto_gia_scelto(self):
        self._auth(
            self.giocatore,
            "post",
            "/api/plot/pasti-in-game/adesione/",
            {
                "evento_id": self.evento.id,
                "pasto_sync_ids": [str(self.pranzo.sync_id)],
                "metodo_pagamento": "PAYPAL",
            },
        )
        resp = self._auth(
            self.master,
            "patch",
            f"/api/plot/api/eventi/{self.evento.id}/",
            {
                "pasti_in_game": [
                    {
                        "sync_id": str(self.cena.sync_id),
                        "nome": "Cena sabato",
                        "costo_euro": "12.00",
                        "ordine": 0,
                        "attiva": True,
                    }
                ]
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        nomi = [row["nome"] for row in resp.data["pasti_in_game"]]
        self.assertEqual(nomi, ["Cena sabato"])
        self.pranzo.refresh_from_db()
        self.assertFalse(self.pranzo.attiva)
        staff = self._auth(
            self.master,
            "get",
            f"/api/plot/api/eventi/{self.evento.id}/pasti-adesioni/",
        )
        self.assertEqual(staff.data["adesioni"][0]["pasti"][0]["nome"], "Pranzo sabato")
        self.assertFalse(staff.data["adesioni"][0]["pasti"][0]["attiva"])

    def test_link_raccolta_visibile_ai_giocatori_iscritti(self):
        resp = self._auth(
            self.master,
            "patch",
            f"/api/plot/api/eventi/{self.evento.id}/",
            {"pasti_in_game_paypal_url": "https://www.paypal.com/paypalme/CuocoPasti/1"},
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["pasti_in_game_paypal_url"], "https://paypal.me/CuocoPasti")

        visto = self._auth(self.giocatore, "get", "/api/plot/pasti-in-game/mie/")
        self.assertEqual(visto.data["eventi"][0]["paypal_raccolta_url"], "https://paypal.me/CuocoPasti")

        rifiuto = self._auth(
            self.master,
            "patch",
            f"/api/plot/api/eventi/{self.evento.id}/",
            {"pasti_in_game_paypal_url": "https://example.com/raccolta"},
        )
        self.assertEqual(rifiuto.status_code, status.HTTP_400_BAD_REQUEST)
