"""Regressione: approvazione proposta di tessitura dalla maschera staff «Valutazione proposte».

Il frontend invia il payload dell'editor tessitura (campi testuali della proposta
inclusi). Qui si verifica che l'approvazione crei la tessitura e non perda la
formula scritta dallo staff.
"""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from personaggi.models import (
    AURA,
    CARATTERISTICA,
    Campagna,
    DEFAULT_WEAVE_FORMULA_TEMPLATE,
    Messaggio,
    Personaggio,
    PropostaTecnica,
    PropostaTecnicaCaratteristica,
    Punteggio,
    STATO_PROPOSTA_APPROVATA,
    STATO_PROPOSTA_IN_VALUTAZIONE,
    TIPO_PROPOSTA_TESSITURA,
    SEZIONE_MODALITA_MANUALE,
    Statistica,
    Tessitura,
    TessituraSezioneCondizionale,
    TipologiaPersonaggio,
)

User = get_user_model()


class ApprovaPropostaTessituraTests(TestCase):
    def setUp(self):
        self.campagna = Campagna.objects.create(
            slug='camp-approva-tes',
            nome='Camp Approva TES',
            attiva=True,
            is_default=True,
            is_base=True,
        )
        self.tipologia = TipologiaPersonaggio.objects.create(nome='Standard Approva TES')
        self.staff = User.objects.create_user(
            username='staff_approva_tes', password='x', is_staff=True, is_superuser=True
        )
        self.giocatore = User.objects.create_user(username='player_approva_tes', password='x')
        self.aura = Punteggio.objects.create(nome='Aura Approva', sigla='AAP', tipo=AURA)
        self.caratteristica = Punteggio.objects.create(
            nome='Caratt Approva', sigla='CAP', tipo=CARATTERISTICA
        )
        self.pg = Personaggio.objects.create(
            nome='PG Approva TES',
            proprietario=self.giocatore,
            campagna=self.campagna,
            tipologia=self.tipologia,
        )
        self.proposta = PropostaTecnica.objects.create(
            personaggio=self.pg,
            tipo=TIPO_PROPOSTA_TESSITURA,
            stato=STATO_PROPOSTA_IN_VALUTAZIONE,
            nome='Soffio di Brace',
            descrizione='Ragionamento del giocatore',
            aura=self.aura,
            livello_proposto=2,
        )
        PropostaTecnicaCaratteristica.objects.create(
            proposta=self.proposta, caratteristica=self.caratteristica, valore=2
        )
        self.client.force_login(self.staff)

    def _url(self):
        return f'/api/personaggi/api/staff/proposta/{self.proposta.pk}/approva/'

    def _payload(self, **overrides):
        """Payload come lo manda `TessituraEditor` in modalità approvazione."""
        payload = {
            'nome': self.proposta.nome,
            'descrizione': self.proposta.descrizione,
            'testo': self.proposta.descrizione,
            'aura_richiesta': self.aura.id,
            'livello': self.proposta.livello,
            'liv': self.proposta.livello_proposto,
            'mattoni_generici': 0,
            'componenti': [{'caratteristica': self.caratteristica.id, 'valore': 2}],
            'prerequisiti': '',
            'svolgimento': '',
            'effetto': '',
            'note_staff': 'ok dallo staff',
            'formula': 'Aura + 1d10',
            'elemento_principale': None,
            'abilita_temporanea': None,
            'statistiche_base': [],
            'costi_attivazione': [],
            'sezioni_condizionali': [],
            'non_acquistabile': False,
            'escluso_negozio_ufficiale': False,
            'non_vendibile': False,
            'usa_effetto_temporaneo': False,
            'durata_effetto_secondi': 0,
            'oggetto_runtime_config': None,
        }
        payload.update(overrides)
        return payload

    def test_approvazione_crea_tessitura_con_formula_dello_staff(self):
        resp = self.client.post(self._url(), self._payload(), content_type='application/json')

        self.assertEqual(resp.status_code, 201, resp.content)
        tessitura = Tessitura.objects.get(proposta_creazione=self.proposta)
        self.assertEqual(tessitura.nome, 'Soffio di Brace')
        self.assertEqual(tessitura.formula, 'Aura + 1d10')
        self.assertEqual(tessitura.componenti.count(), 1)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, STATO_PROPOSTA_APPROVATA)

    def test_formula_vuota_ricade_sul_template_di_default(self):
        """Senza formula dallo staff la tessitura non deve nascere senza formula."""
        resp = self.client.post(
            self._url(), self._payload(formula=''), content_type='application/json'
        )

        self.assertEqual(resp.status_code, 201, resp.content)
        tessitura = Tessitura.objects.get(proposta_creazione=self.proposta)
        self.assertEqual(tessitura.formula, DEFAULT_WEAVE_FORMULA_TEMPLATE)

    def test_formula_assente_dal_payload_ricade_sul_template_di_default(self):
        payload = self._payload()
        payload.pop('formula')

        resp = self.client.post(self._url(), payload, content_type='application/json')

        self.assertEqual(resp.status_code, 201, resp.content)
        tessitura = Tessitura.objects.get(proposta_creazione=self.proposta)
        self.assertEqual(tessitura.formula, DEFAULT_WEAVE_FORMULA_TEMPLATE)


class TessituraStaffEditorTests(TestCase):
    """Maschera staff «Tessiture»: creazione e modifica non devono perdere la formula."""

    def setUp(self):
        Campagna.objects.create(
            slug='camp-editor-tes',
            nome='Camp Editor TES',
            attiva=True,
            is_default=True,
            is_base=True,
        )
        self.staff = User.objects.create_user(
            username='staff_editor_tes', password='x', is_staff=True, is_superuser=True
        )
        self.aura = Punteggio.objects.create(nome='Aura Editor', sigla='AED', tipo=AURA)
        self.caratteristica = Punteggio.objects.create(
            nome='Caratt Editor', sigla='CED', tipo=CARATTERISTICA
        )
        self.client.force_login(self.staff)

    def _payload(self, **overrides):
        payload = {
            'nome': 'Tessitura Editor',
            'testo': 'Descrizione',
            'formula': 'Aura + 2d6',
            'aura_richiesta': self.aura.id,
            'elemento_principale': None,
            'abilita_temporanea': None,
            'componenti': [{'caratteristica': self.caratteristica.id, 'valore': 1}],
            'statistiche_base': [],
            'costi_attivazione': [],
            'sezioni_condizionali': [],
            'non_acquistabile': False,
            'escluso_negozio_ufficiale': False,
            'non_vendibile': False,
            'usa_effetto_temporaneo': False,
            'durata_effetto_secondi': 0,
            'oggetto_runtime_config': None,
        }
        payload.update(overrides)
        return payload

    def test_creazione_conserva_la_formula(self):
        resp = self.client.post(
            '/api/personaggi/api/staff/tessiture/', self._payload(), content_type='application/json'
        )

        self.assertEqual(resp.status_code, 201, resp.content)
        tessitura = Tessitura.objects.get(nome='Tessitura Editor')
        self.assertEqual(tessitura.formula, 'Aura + 2d6')

    def test_modifica_conserva_la_formula_riscritta(self):
        tessitura = Tessitura.objects.create(
            nome='Tessitura Esistente', aura_richiesta=self.aura, formula='Vecchia formula'
        )

        resp = self.client.patch(
            f'/api/personaggi/api/staff/tessiture/{tessitura.pk}/',
            self._payload(nome='Tessitura Esistente', formula='Nuova formula'),
            content_type='application/json',
        )

        self.assertEqual(resp.status_code, 200, resp.content)
        tessitura.refresh_from_db()
        self.assertEqual(tessitura.formula, 'Nuova formula')

    def test_modifica_puo_svuotare_la_formula(self):
        """Sulla maschera standard lo staff deve poter azzerare la formula a mano."""
        tessitura = Tessitura.objects.create(
            nome='Tessitura Da Svuotare', aura_richiesta=self.aura, formula='Qualcosa'
        )

        resp = self.client.patch(
            f'/api/personaggi/api/staff/tessiture/{tessitura.pk}/',
            {'formula': ''},
            content_type='application/json',
        )

        self.assertEqual(resp.status_code, 200, resp.content)
        tessitura.refresh_from_db()
        self.assertEqual(tessitura.formula, '')

    def test_modifica_senza_sezioni_non_cancella_le_esistenti(self):
        tessitura = Tessitura.objects.create(
            nome='Tessitura Con Flag', aura_richiesta=self.aura, formula='Aura + 1'
        )
        TessituraSezioneCondizionale.objects.create(
            tessitura=tessitura,
            ordine=0,
            modalita=SEZIONE_MODALITA_MANUALE,
            etichetta='Intensifica',
            testo='Se intensifichi.',
            condizioni={'operator': 'AND', 'requisiti': []},
        )

        resp = self.client.patch(
            f'/api/personaggi/api/staff/tessiture/{tessitura.pk}/',
            {'formula': 'Aura + 3'},
            content_type='application/json',
        )

        self.assertEqual(resp.status_code, 200, resp.content)
        tessitura.refresh_from_db()
        self.assertEqual(tessitura.formula, 'Aura + 3')
        self.assertEqual(tessitura.sezioni_condizionali.count(), 1)
        self.assertEqual(tessitura.sezioni_condizionali.first().etichetta, 'Intensifica')

    def test_opzioni_semantiche_espongono_il_template_di_default(self):
        resp = self.client.get('/api/personaggi/api/staff/formula-semantic-options/')

        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(
            resp.json().get('formula_default_template'), DEFAULT_WEAVE_FORMULA_TEMPLATE
        )


class ApprovaPropostaCreditiEBozzaTests(TestCase):
    """Crediti insufficienti: niente tecnica finché lo staff non sceglie bozza o passivo."""

    def setUp(self):
        self.campagna = Campagna.objects.create(
            slug='camp-bozza-tes',
            nome='Camp Bozza TES',
            attiva=True,
            is_default=True,
            is_base=True,
        )
        self.tipologia = TipologiaPersonaggio.objects.create(nome='Standard Bozza TES')
        self.staff = User.objects.create_user(
            username='staff_bozza_tes', password='x', is_staff=True, is_superuser=True
        )
        self.giocatore = User.objects.create_user(username='player_bozza_tes', password='x')
        self.stat = Statistica.objects.create(
            nome='Costo bozza tessitura',
            sigla='CBT',
            parametro='CBT',
            is_costo=True,
            valore_base_predefinito=100,
        )
        self.aura = Punteggio.objects.create(
            nome='Aura Bozza',
            sigla='ABO',
            tipo=AURA,
            stat_costo_creazione_tessitura=self.stat,
        )
        self.caratteristica = Punteggio.objects.create(
            nome='Caratt Bozza', sigla='CBO', tipo=CARATTERISTICA
        )
        self.pg = Personaggio.objects.create(
            nome='PG Bozza TES',
            proprietario=self.giocatore,
            campagna=self.campagna,
            tipologia=self.tipologia,
        )
        self.proposta = PropostaTecnica.objects.create(
            personaggio=self.pg,
            tipo=TIPO_PROPOSTA_TESSITURA,
            stato=STATO_PROPOSTA_IN_VALUTAZIONE,
            nome='Soffio in bozza',
            descrizione='Ragionamento',
            aura=self.aura,
        )
        PropostaTecnicaCaratteristica.objects.create(
            proposta=self.proposta, caratteristica=self.caratteristica, valore=2
        )
        self.client.force_login(self.staff)

    def _payload(self, **overrides):
        payload = {
            'nome': 'Soffio rifinito',
            'descrizione': self.proposta.descrizione,
            'testo': 'Testo staff',
            'aura_richiesta': self.aura.id,
            'livello': 2,
            'componenti': [{'caratteristica': self.caratteristica.id, 'valore': 2}],
            'formula': 'Aura + 1d10',
            'statistiche_base': [],
            'costi_attivazione': [],
            'sezioni_condizionali': [],
            'note_staff': '',
        }
        payload.update(overrides)
        return payload

    def _approva(self, **overrides):
        return self.client.post(
            f'/api/personaggi/api/staff/proposta/{self.proposta.pk}/approva/',
            self._payload(**overrides),
            content_type='application/json',
        )

    def _bozza(self, payload=None):
        return self.client.post(
            f'/api/personaggi/api/staff/proposta/{self.proposta.pk}/bozza/',
            payload if payload is not None else self._payload(),
            content_type='application/json',
        )

    def test_crediti_insufficienti_non_crea_la_tecnica(self):
        resp = self._approva()

        self.assertEqual(resp.status_code, 400, resp.content)
        body = resp.json()
        self.assertEqual(body['code'], 'crediti_insufficienti')
        self.assertEqual(Decimal(body['costo_richiesto']), Decimal('200'))
        self.assertEqual(Decimal(body['crediti_posseduti']), Decimal('0'))
        self.assertEqual(Decimal(body['passivo']), Decimal('200'))
        self.assertFalse(Tessitura.objects.filter(proposta_creazione=self.proposta).exists())
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, STATO_PROPOSTA_IN_VALUTAZIONE)

    def test_passivo_assegna_e_chiude_la_proposta(self):
        self.pg.modifica_crediti(Decimal('40'), 'acconto')

        resp = self._approva(consenti_passivo=True)

        self.assertEqual(resp.status_code, 201, resp.content)
        body = resp.json()
        self.assertTrue(body['passivo'])
        self.assertEqual(Decimal(body['saldo']), Decimal('-160'))
        tessitura = Tessitura.objects.get(proposta_creazione=self.proposta)
        self.assertEqual(tessitura.formula, 'Aura + 1d10')
        self.assertEqual(tessitura.nome, 'Soffio rifinito')
        self.pg.refresh_from_db()
        self.assertEqual(self.pg.crediti, Decimal('-160'))
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, STATO_PROPOSTA_APPROVATA)
        self.assertIsNone(self.proposta.bozza_staff)
        testo = Messaggio.objects.filter(destinatario_personaggio=self.pg).latest('id').testo
        self.assertIn('passivo', testo)
        self.assertIn('-160', testo)

    def test_bozza_resta_appesa_e_il_giocatore_non_la_vede(self):
        resp = self._bozza()

        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        self.assertTrue(body['ha_bozza_staff'])
        self.assertEqual(body['bozza_staff']['formula'], 'Aura + 1d10')
        self.assertEqual(body['bozza_staff']['nome'], 'Soffio rifinito')
        self.assertNotIn('consenti_passivo', body['bozza_staff'])
        self.assertFalse(Tessitura.objects.filter(proposta_creazione=self.proposta).exists())
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, STATO_PROPOSTA_IN_VALUTAZIONE)
        self.assertIsNotNone(self.proposta.bozza_staff_at)

        self.client.force_login(self.giocatore)
        vista = self.client.get(f'/api/personaggi/api/proposte/{self.proposta.pk}/')
        self.assertEqual(vista.status_code, 200, vista.content)
        pubblico = vista.json()
        self.assertNotIn('bozza_staff', pubblico)
        self.assertNotIn('ha_bozza_staff', pubblico)
        self.assertNotIn('bozza_staff_at', pubblico)

        negata = self.client.post(
            f'/api/personaggi/api/staff/proposta/{self.proposta.pk}/bozza/',
            self._payload(),
            content_type='application/json',
        )
        self.assertEqual(negata.status_code, 403, negata.content)

    def test_approvazione_dopo_la_bozza_la_cancella(self):
        self.assertEqual(self._bozza().status_code, 200)
        self.pg.modifica_crediti(Decimal('500'), 'stipendio')

        resp = self._approva()

        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertFalse(resp.json()['passivo'])
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, STATO_PROPOSTA_APPROVATA)
        self.assertIsNone(self.proposta.bozza_staff)
        self.assertIsNone(self.proposta.bozza_staff_at)

    def test_bozza_rifiuta_payload_non_oggetto_e_proposta_chiusa(self):
        resp = self.client.post(
            f'/api/personaggi/api/staff/proposta/{self.proposta.pk}/bozza/',
            [],
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 400, resp.content)

        self.proposta.stato = STATO_PROPOSTA_APPROVATA
        self.proposta.save(update_fields=['stato', 'updated_at'])
        resp = self._bozza()
        self.assertEqual(resp.status_code, 400, resp.content)
