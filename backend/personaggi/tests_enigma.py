"""Enigmi QR: domanda, sequenza, cattura senza effetto, premi."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from gestione_plot.models import Evento, Missione, MissioneEvento, MissioneRisoluzione
from personaggi.enigma_models import Enigma, EnigmaSessione
from personaggi.enigma_service import normalizza_risposta
from personaggi.models import Manifesto, Oggetto, OggettoBase, QrCode, Personaggio


class NormalizzaRispostaTests(TestCase):
    def test_accenti_simboli_e_eszett(self):
        self.assertEqual(normalizza_risposta("L'albero!"), "lalbero")
        self.assertEqual(normalizza_risposta("ALBERO"), "albero")
        self.assertEqual(normalizza_risposta("è"), "e")
        self.assertEqual(normalizza_risposta("Ä"), "a")
        self.assertEqual(normalizza_risposta("Straße"), "strasse")
        self.assertEqual(normalizza_risposta("  "), "")


class EnigmaApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="enigmista", password="pass")
        self.client.force_authenticate(self.user)
        self.pg = Personaggio.objects.create(nome="PG Enigma", proprietario=self.user)

    def _scan(self, qr):
        return self.client.get(
            f"/api/personaggi/api/qrcode/{qr.id}/",
            {"personaggio_id": self.pg.id},
        )

    def test_domanda_testo_e_multipla_vuota(self):
        enigma = Enigma.objects.create(
            nome="Porta",
            testo="Come si apre?",
            tipo=Enigma.TIPO_DOMANDA,
            modalita_risposta=Enigma.RISPOSTA_TESTO,
            testo_successo="Aperta.",
            testo_fallimento="No.",
        )
        enigma.risposte_accettate.create(testo="L'albero!")
        qr = QrCode.objects.create(vista=enigma)

        scan = self._scan(qr)
        self.assertEqual(scan.status_code, 200)
        self.assertEqual(scan.data["tipo_modello"], "enigma")
        self.assertNotIn("corretta", str(scan.data["dati"].get("opzioni")))
        sid = scan.data["dati"]["sessione_id"]

        male = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/invia/", {"testo": "no"}, format="json")
        self.assertEqual(male.data["dati"]["feedback"], "sbagliato")
        self.assertEqual(male.data["dati"]["stato"], "aperta")

        bene = self.client.post(
            f"/api/personaggi/api/enigmi/sessione/{sid}/invia/",
            {"testo": "l-albero!!!"},
            format="json",
        )
        self.assertEqual(bene.data["dati"]["feedback"], "risolto")
        self.assertEqual(bene.data["messaggio"], "Aperta.")

        vuota = Enigma.objects.create(
            nome="Nessuna",
            testo="Quali?",
            tipo=Enigma.TIPO_DOMANDA,
            modalita_risposta=Enigma.RISPOSTA_MULTIPLA,
            testo_successo="Esatto, nessuna.",
        )
        vuota.opzioni.create(testo="A", corretta=False, ordine=0)
        vuota.opzioni.create(testo="B", corretta=False, ordine=1)
        qr_vuota = QrCode.objects.create(vista=vuota)
        scan_v = self._scan(qr_vuota)
        sid_v = scan_v.data["dati"]["sessione_id"]
        self.assertTrue(all("corretta" not in op for op in scan_v.data["dati"]["opzioni"]))
        ok = self.client.post(
            f"/api/personaggi/api/enigmi/sessione/{sid_v}/invia/",
            {"opzione_ids": []},
            format="json",
        )
        self.assertEqual(ok.data["dati"]["stato"], "risolta")

    def test_sequenza_non_attiva_i_pezzi_finche_non_e_corretta(self):
        pezzi = []
        for nome in ("Alfa", "Beta", "Gamma"):
            manifesto = Manifesto.objects.create(nome=nome, testo=f"<p>{nome}</p>")
            pezzi.append(QrCode.objects.create(vista=manifesto))
        intruso = QrCode.objects.create(vista=Manifesto.objects.create(nome="Extra", testo="no"))
        enigma = Enigma.objects.create(
            nome="Tris",
            testo="Tre sigilli",
            tipo=Enigma.TIPO_SEQUENZA,
            ordine_rilevante=True,
            modalita_soluzione=Enigma.SOLUZIONE_ESATTA,
            extra=Enigma.EXTRA_FALLISCE,
            riordino_su_dispositivo=True,
            testo_successo="Sigilli aperti.",
            testo_fallimento="Ordine sbagliato.",
        )
        for i, qr in enumerate(pezzi):
            enigma.pezzi.create(qr_code=qr, ordine=i)
        trigger = QrCode.objects.create(vista=enigma)

        aperto = self._scan(trigger)
        self.assertEqual(aperto.data["tipo_modello"], "enigma")
        self.assertTrue(aperto.data["dati"]["cattura"])
        sid = aperto.data["dati"]["sessione_id"]

        catturato = self._scan(pezzi[0])
        self.assertEqual(catturato.data["tipo_modello"], "enigma")
        self.assertEqual(catturato.data["dati"]["testo"], "Tre sigilli")
        self.assertNotIn("<p>Alfa</p>", str(catturato.data))
        self.assertEqual(catturato.data["dati"]["pezzi"][0]["qr_code_id"], pezzi[0].id)

        self._scan(pezzi[2])
        self._scan(pezzi[1])
        male = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/invia/", {}, format="json")
        self.assertEqual(male.data["dati"]["feedback"], "sbagliato")

        self.client.post(
            f"/api/personaggi/api/enigmi/sessione/{sid}/riordina/",
            {"ordine": [pezzi[0].id, pezzi[1].id, pezzi[2].id]},
            format="json",
        )
        bene = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/invia/", {}, format="json")
        self.assertEqual(bene.data["dati"]["stato"], "attivazione")

        passo = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/attiva/", {}, format="json")
        self.assertEqual(passo.status_code, 200)
        self.assertEqual(passo.data["dati"]["effetto"]["tipo_modello"], "manifesto")
        self.assertIn("Alfa", passo.data["dati"]["effetto"]["dati"]["testo"])

        extra = self._scan(intruso)
        self.assertEqual(extra.data["dati"]["feedback"], "attivazione")
        self.assertEqual(extra.data["tipo_modello"], "enigma")

    def test_parziale_ignora_extra_e_assegna_oggetto_e_task(self):
        qrs = [QrCode.objects.create() for _ in range(3)]
        template = OggettoBase.objects.create(nome="Chiave enigma", costo=0)
        evento = Evento.objects.create(
            titolo="Evento enigma",
            data_inizio=timezone.now(),
            data_fine=timezone.now() + timedelta(days=1),
            started_at=timezone.now(),
        )
        evento.partecipanti.add(self.pg)
        missione = Missione.objects.create(titolo="Apri il sigillo", reward_crediti=0, reward_prestigio=0)
        MissioneEvento.objects.create(missione=missione, evento=evento)
        enigma = Enigma.objects.create(
            nome="Parziale",
            testo="Due su tre",
            tipo=Enigma.TIPO_SEQUENZA,
            ordine_rilevante=False,
            modalita_soluzione=Enigma.SOLUZIONE_PARZIALE,
            soglia_parziale=2,
            extra=Enigma.EXTRA_IGNORA,
            testo_successo="Fatto.",
            missione=missione,
        )
        for i, qr in enumerate(qrs):
            enigma.pezzi.create(qr_code=qr, ordine=i)
        enigma.premi.create(tipo="oggetto_base", oggetto_base=template, ordine=0)
        trigger = QrCode.objects.create(vista=enigma)
        altro = QrCode.objects.create()

        scan = self._scan(trigger)
        sid = scan.data["dati"]["sessione_id"]
        self._scan(qrs[2])
        self._scan(altro)
        self._scan(qrs[0])
        bene = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/invia/", {}, format="json")
        self.assertEqual(bene.data["dati"]["stato"], "attivazione")
        oggetto = Oggetto.objects.get(nome="Chiave enigma")
        self.assertEqual(oggetto.inventario_corrente.pk, self.pg.pk)
        self.assertTrue(
            MissioneRisoluzione.objects.filter(missione=missione, personaggio=self.pg).exists()
        )
        sessione = EnigmaSessione.objects.get(pk=sid)
        self.assertTrue(sessione.premi_assegnati)

        di_nuovo = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/invia/", {}, format="json")
        self.assertEqual(di_nuovo.data["dati"]["stato"], "attivazione")
        self.assertEqual(Oggetto.objects.filter(nome="Chiave enigma").count(), 1)

    def test_inserimento_per_codice_solo_staff(self):
        pezzi = [QrCode.objects.create() for _ in range(3)]
        enigma = Enigma.objects.create(
            nome="Codice",
            testo="Tre pezzi",
            tipo=Enigma.TIPO_SEQUENZA,
            ordine_rilevante=False,
            modalita_soluzione=Enigma.SOLUZIONE_ESATTA,
            extra=Enigma.EXTRA_IGNORA,
        )
        for i, qr in enumerate(pezzi):
            enigma.pezzi.create(qr_code=qr, ordine=i)
        trigger = QrCode.objects.create(vista=enigma)
        scan = self._scan(trigger)
        sid = scan.data["dati"]["sessione_id"]

        negato = self.client.post(
            f"/api/personaggi/api/enigmi/sessione/{sid}/aggiungi/",
            {"qr_code_id": pezzi[0].id},
            format="json",
        )
        self.assertEqual(negato.status_code, 403)
        self.assertEqual(EnigmaSessione.objects.get(pk=sid).inserimenti.count(), 0)

        via_scan = self._scan(pezzi[0])
        self.assertEqual(via_scan.data["dati"]["pezzi"][0]["qr_code_id"], pezzi[0].id)

        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        concesso = self.client.post(
            f"/api/personaggi/api/enigmi/sessione/{sid}/aggiungi/",
            {"qr_code_id": pezzi[1].id},
            format="json",
        )
        self.assertEqual(concesso.status_code, 200)
        ids = [p["qr_code_id"] for p in concesso.data["dati"]["pezzi"]]
        self.assertEqual(ids, [pezzi[0].id, pezzi[1].id])

    def test_staff_rifiuta_sequenza_corta(self):
        staff = User.objects.create_superuser(username="masterenigma", password="pass", email="m@kor.test")
        client = APIClient()
        client.force_authenticate(staff)
        r = client.post(
            "/api/personaggi/api/staff/enigmi/",
            {
                "nome": "Corta",
                "tipo": "sequenza",
                "pezzi": [],
                "modalita_soluzione": "esatta",
                "extra": "fallisce",
            },
            format="json",
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn("tre", r.data["error"])

    def test_premio_solo_primo_ma_task_anche_al_secondo(self):
        evento = Evento.objects.create(
            titolo="Evento limite",
            data_inizio=timezone.now(),
            data_fine=timezone.now() + timedelta(days=1),
            started_at=timezone.now(),
        )
        altro_user = User.objects.create_user(username="secondo", password="pass")
        altro = Personaggio.objects.create(nome="PG Secondo", proprietario=altro_user)
        evento.partecipanti.add(self.pg, altro)
        missione = Missione.objects.create(titolo="Task condivisa", reward_crediti=0, reward_prestigio=0)
        MissioneEvento.objects.create(missione=missione, evento=evento)
        enigma = Enigma.objects.create(
            nome="Uno solo",
            testo="",
            tipo=Enigma.TIPO_DOMANDA,
            modalita_risposta=Enigma.RISPOSTA_TESTO,
            testo_successo="Ok.",
            missione=missione,
            premi_massimi=1,
        )
        domanda = enigma.domande.create(testo="Parola?", modalita_risposta=Enigma.RISPOSTA_TESTO)
        domanda.risposte_accettate.create(enigma=enigma, testo="apri")
        enigma.premi.create(tipo="crediti_deposito", importo=10, ordine=0)
        qr = QrCode.objects.create(vista=enigma)

        deposito_prima = self.pg.crediti_deposito
        sid = self._scan(qr).data["dati"]["sessione_id"]
        primo = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/invia/", {"testo": "apri"}, format="json")
        self.assertFalse(primo.data["dati"]["esito"]["premio_negato"])
        self.pg = Personaggio.objects.get(pk=self.pg.pk)
        self.assertEqual(self.pg.crediti_deposito, deposito_prima + 10)

        client2 = APIClient()
        client2.force_authenticate(altro_user)
        deposito_altro = altro.crediti_deposito
        scan2 = client2.get(f"/api/personaggi/api/qrcode/{qr.id}/", {"personaggio_id": altro.id})
        sid2 = scan2.data["dati"]["sessione_id"]
        secondo = client2.post(f"/api/personaggi/api/enigmi/sessione/{sid2}/invia/", {"testo": "apri"}, format="json")
        self.assertEqual(secondo.data["dati"]["stato"], "risolta")
        self.assertTrue(secondo.data["dati"]["esito"]["premio_negato"])
        altro = Personaggio.objects.get(pk=altro.pk)
        self.assertEqual(altro.crediti_deposito, deposito_altro)
        self.assertTrue(MissioneRisoluzione.objects.filter(missione=missione, personaggio=altro).exists())

    def test_ordine_sbagliato_senza_riordino_svuota_la_lista(self):
        pezzi = [QrCode.objects.create() for _ in range(3)]
        enigma = Enigma.objects.create(
            nome="Riscansiona",
            tipo=Enigma.TIPO_SEQUENZA,
            ordine_rilevante=True,
            modalita_soluzione=Enigma.SOLUZIONE_ESATTA,
            extra=Enigma.EXTRA_IGNORA,
            riordino_su_dispositivo=False,
        )
        for i, qr in enumerate(pezzi):
            enigma.pezzi.create(qr_code=qr, ordine=i)
        trigger = QrCode.objects.create(vista=enigma)
        sid = self._scan(trigger).data["dati"]["sessione_id"]
        self._scan(pezzi[1])
        self._scan(pezzi[0])
        self._scan(pezzi[2])
        male = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/invia/", {}, format="json")
        self.assertEqual(male.data["dati"]["feedback"], "sbagliato")
        self.assertEqual(male.data["dati"]["pezzi"], [])
        negato = self.client.post(
            f"/api/personaggi/api/enigmi/sessione/{sid}/riordina/",
            {"ordine": [pezzi[0].id]},
            format="json",
        )
        self.assertIn("scansiona", negato.data["messaggio"].lower())

    def test_piu_domande_tutte_e_una(self):
        enigma = Enigma.objects.create(
            nome="Due domande",
            tipo=Enigma.TIPO_DOMANDA,
            modalita_domande=Enigma.DOMANDE_TUTTE,
            testo_successo="Tutte.",
        )
        d1 = enigma.domande.create(testo="Uno?", modalita_risposta=Enigma.RISPOSTA_TESTO, ordine=0)
        d1.risposte_accettate.create(enigma=enigma, testo="alfa")
        d2 = enigma.domande.create(testo="Due?", modalita_risposta=Enigma.RISPOSTA_TESTO, ordine=1)
        d2.risposte_accettate.create(enigma=enigma, testo="beta")
        qr = QrCode.objects.create(vista=enigma)
        sid = self._scan(qr).data["dati"]["sessione_id"]
        meta = self.client.post(
            f"/api/personaggi/api/enigmi/sessione/{sid}/invia/",
            {"risposte": [
                {"domanda_id": str(d1.id), "testo": "alfa"},
                {"domanda_id": str(d2.id), "testo": "no"},
            ]},
            format="json",
        )
        self.assertEqual(meta.data["dati"]["feedback"], "sbagliato")
        enigma.modalita_domande = Enigma.DOMANDE_UNA
        enigma.save(update_fields=["modalita_domande"])
        una = self.client.post(
            f"/api/personaggi/api/enigmi/sessione/{sid}/invia/",
            {"risposte": [
                {"domanda_id": str(d1.id), "testo": "alfa"},
                {"domanda_id": str(d2.id), "testo": "no"},
            ]},
            format="json",
        )
        self.assertEqual(una.data["dati"]["stato"], "risolta")

    def test_premi_cumulativi_e_reset(self):
        from personaggi.models import AURA, ConsumabilePersonaggio, Punteggio, Tessitura

        aura = Punteggio.objects.create(nome="Aura enigma", sigla="AEN", tipo=AURA)
        tessitura = Tessitura.objects.create(nome="Palla di fuoco", testo="Fuoco", aura_richiesta=aura)
        enigma = Enigma.objects.create(
            nome="Bottino",
            tipo=Enigma.TIPO_DOMANDA,
            premi_illimitati=True,
            testo_successo="Preso.",
        )
        domanda = enigma.domande.create(testo="?", modalita_risposta=Enigma.RISPOSTA_TESTO)
        domanda.risposte_accettate.create(enigma=enigma, testo="si")
        enigma.premi.create(tipo="crediti_corrente", importo=5, ordine=0)
        enigma.premi.create(tipo="consumabile", tessitura=tessitura, quantita=2, ordine=1)
        enigma.premi.create(tipo="punti_caratteristica", quantita=3, ordine=2)
        qr = QrCode.objects.create(vista=enigma)
        prima_pc = self.pg.punti_caratteristica
        prima_corrente = self.pg.crediti_corrente
        sid = self._scan(qr).data["dati"]["sessione_id"]
        ok = self.client.post(f"/api/personaggi/api/enigmi/sessione/{sid}/invia/", {"testo": "si"}, format="json")
        self.assertEqual(ok.data["dati"]["stato"], "risolta")
        self.pg = Personaggio.objects.get(pk=self.pg.pk)
        self.assertEqual(self.pg.crediti_corrente, prima_corrente + 5)
        self.assertEqual(ConsumabilePersonaggio.objects.filter(personaggio=self.pg, nome="Palla di fuoco").count(), 2)
        self.assertEqual(self.pg.punti_caratteristica, prima_pc + 3)

        staff = User.objects.create_superuser(username="resetenigma", password="pass", email="r@kor.test")
        client = APIClient()
        client.force_authenticate(staff)
        reset = client.post(f"/api/personaggi/api/staff/enigmi/{enigma.pk}/reset/", {}, format="json")
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(enigma.erogazioni.count(), 0)
        di_nuovo = self._scan(qr)
        self.assertEqual(di_nuovo.data["dati"]["stato"], "aperta")
