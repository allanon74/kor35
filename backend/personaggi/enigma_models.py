"""
Enigma: tipo di QR risolto dopo la scansione (domanda o sequenza).

Non è un minigioco che precede un altro QR. La scansione del QR scatenante
apre la schermata di risoluzione, come un manifesto o un negozio.
"""
from __future__ import annotations

import uuid

from django.db import models
from django.db.models import Q

from personaggi.models import A_vista


class Enigma(A_vista):
    """Contenuto QR. `testo` (da A_vista) è la domanda o la consegna."""

    TIPO_DOMANDA = "domanda"
    TIPO_SEQUENZA = "sequenza"
    TIPO_CHOICES = (
        (TIPO_DOMANDA, "Domanda"),
        (TIPO_SEQUENZA, "Sequenza"),
    )

    RISPOSTA_SINGOLA = "singola"
    RISPOSTA_MULTIPLA = "multipla"
    RISPOSTA_TESTO = "testo"
    RISPOSTA_CHOICES = (
        (RISPOSTA_SINGOLA, "Scelta singola"),
        (RISPOSTA_MULTIPLA, "Scelta multipla"),
        (RISPOSTA_TESTO, "Testo libero"),
    )

    SOLUZIONE_ESATTA = "esatta"
    SOLUZIONE_PARZIALE = "parziale"
    SOLUZIONE_CHOICES = (
        (SOLUZIONE_ESATTA, "Esatta"),
        (SOLUZIONE_PARZIALE, "Parziale"),
    )

    EXTRA_FALLISCE = "fallisce"
    EXTRA_IGNORA = "ignora"
    EXTRA_CHOICES = (
        (EXTRA_FALLISCE, "Un QR fuori elenco fa fallire"),
        (EXTRA_IGNORA, "I QR fuori elenco non contano"),
    )

    DOMANDE_CASO = "caso"
    DOMANDE_UNA = "una"
    DOMANDE_TUTTE = "tutte"
    DOMANDE_CHOICES = (
        (DOMANDE_CASO, "Una domanda estratta a caso"),
        (DOMANDE_UNA, "Basta una risposta giusta"),
        (DOMANDE_TUTTE, "Servono tutte le risposte giuste"),
    )

    RIGEN_NESSUNA = "nessuna"
    RIGEN_GLOBALE = "globale"
    RIGEN_PERSONAGGIO = "personaggio"
    RIGEN_CHOICES = (
        (RIGEN_NESSUNA, "Nessuna rigenerazione"),
        (RIGEN_GLOBALE, "Una finestra per tutto l'enigma"),
        (RIGEN_PERSONAGGIO, "Una finestra per ogni personaggio"),
    )

    tipo = models.CharField(max_length=16, choices=TIPO_CHOICES, default=TIPO_DOMANDA, db_index=True)
    testo_successo = models.TextField(blank=True, default="")
    testo_fallimento = models.TextField(blank=True, default="")

    modalita_risposta = models.CharField(
        max_length=16,
        choices=RISPOSTA_CHOICES,
        blank=True,
        default="",
        help_text="Copia della prima domanda, per i record creati prima delle domande multiple.",
    )
    modalita_domande = models.CharField(
        max_length=16,
        choices=DOMANDE_CHOICES,
        default=DOMANDE_TUTTE,
        help_text="Come si considera risolto un enigma con più domande.",
    )
    riordino_su_dispositivo = models.BooleanField(
        default=False,
        help_text="Sequenza: se falso, un ordine sbagliato obbliga a riscansionare tutti i QR.",
    )
    premi_illimitati = models.BooleanField(
        default=False,
        help_text="Se vero, ogni soluzione corretta può ricevere il premio.",
    )
    premi_massimi = models.PositiveIntegerField(
        default=1,
        help_text="Quante erogazioni del premio sono ammesse. Default: solo il primo risolutore.",
    )
    rigenerazione = models.CharField(
        max_length=16,
        choices=RIGEN_CHOICES,
        default=RIGEN_NESSUNA,
    )
    rigenerazione_ore = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Ore della finestra di rigenerazione.",
    )
    ordine_rilevante = models.BooleanField(
        default=True,
        help_text="Sequenza: l'ordine di inserimento deve rispettare l'ordine della soluzione.",
    )
    modalita_soluzione = models.CharField(
        max_length=16,
        choices=SOLUZIONE_CHOICES,
        blank=True,
        default="",
    )
    soglia_parziale = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Con soluzione parziale: quanti pezzi della soluzione servono almeno.",
    )
    extra = models.CharField(
        max_length=16,
        choices=EXTRA_CHOICES,
        blank=True,
        default="",
        help_text="Cosa fare dei QR inseriti che non sono nella soluzione.",
    )
    missione = models.ForeignKey(
        "gestione_plot.Missione",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enigmi",
        help_text="Task da segnare risolta quando l'enigma è corretto.",
    )

    class Meta:
        verbose_name = "Enigma"
        verbose_name_plural = "Enigmi"

    def __str__(self):
        return self.nome or f"Enigma {self.pk}"


class EnigmaDomanda(models.Model):
    """Una domanda dell'enigma. Un enigma a domande ne ha almeno una."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="domande")
    testo = models.TextField(blank=True, default="")
    modalita_risposta = models.CharField(max_length=16, choices=Enigma.RISPOSTA_CHOICES)
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordine", "created_at"]
        verbose_name = "Domanda enigma"
        verbose_name_plural = "Domande enigma"

    def __str__(self):
        return (self.testo or "")[:80] or f"Domanda {self.pk}"


class EnigmaOpzione(models.Model):
    """Voce di una domanda a scelta. `corretta` non esce verso il giocatore."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="opzioni")
    domanda = models.ForeignKey(
        EnigmaDomanda,
        on_delete=models.CASCADE,
        related_name="opzioni",
        null=True,
        blank=True,
    )
    testo = models.CharField(max_length=500)
    corretta = models.BooleanField(default=False)
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordine", "created_at"]
        verbose_name = "Opzione enigma"
        verbose_name_plural = "Opzioni enigma"

    def __str__(self):
        return self.testo


class EnigmaRispostaAccettata(models.Model):
    """Una delle risposte testuali accettate. Il confronto è normalizzato."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="risposte_accettate")
    domanda = models.ForeignKey(
        EnigmaDomanda,
        on_delete=models.CASCADE,
        related_name="risposte_accettate",
        null=True,
        blank=True,
    )
    testo = models.CharField(max_length=500)
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordine", "created_at"]
        verbose_name = "Risposta accettata"
        verbose_name_plural = "Risposte accettate"

    def __str__(self):
        return self.testo


class EnigmaPezzo(models.Model):
    """QR che fa parte della soluzione di una sequenza, nell'ordine previsto."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="pezzi")
    qr_code = models.ForeignKey("personaggi.QrCode", on_delete=models.CASCADE, related_name="pezzi_enigma")
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordine", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["enigma", "qr_code"], name="uq_enigma_pezzo_qr"),
        ]
        verbose_name = "Pezzo enigma"
        verbose_name_plural = "Pezzi enigma"

    def __str__(self):
        return f"{self.enigma_id} ← {self.qr_code_id}"


class EnigmaPremio(models.Model):
    """Oggetto o tecnica assegnati al personaggio quando la soluzione è giusta."""

    TIPO_OGGETTO = "oggetto_base"
    TIPO_TESSITURA = "tessitura"
    TIPO_CERIMONIALE = "cerimoniale"
    TIPO_INFUSIONE = "infusione"
    TIPO_CONSUMABILE = "consumabile"
    TIPO_CREDITI_DEPOSITO = "crediti_deposito"
    TIPO_CREDITI_CORRENTE = "crediti_corrente"
    TIPO_PUNTI = "punti_caratteristica"
    TIPO_CHOICES = (
        (TIPO_OGGETTO, "Oggetto"),
        (TIPO_TESSITURA, "Tessitura"),
        (TIPO_CERIMONIALE, "Cerimoniale"),
        (TIPO_INFUSIONE, "Infusione"),
        (TIPO_CONSUMABILE, "Consumabile"),
        (TIPO_CREDITI_DEPOSITO, "Crediti di deposito"),
        (TIPO_CREDITI_CORRENTE, "Crediti correnti"),
        (TIPO_PUNTI, "Punti caratteristica"),
    )
    TIPI_CATALOGO = (TIPO_OGGETTO, TIPO_TESSITURA, TIPO_CERIMONIALE, TIPO_INFUSIONE, TIPO_CONSUMABILE)
    TIPI_IMPORTO = (TIPO_CREDITI_DEPOSITO, TIPO_CREDITI_CORRENTE, TIPO_PUNTI)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="premi")
    tipo = models.CharField(max_length=32, choices=TIPO_CHOICES)
    oggetto_base = models.ForeignKey(
        "personaggi.OggettoBase",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="premi_enigma",
    )
    tessitura = models.ForeignKey(
        "personaggi.Tessitura",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="premi_enigma",
    )
    cerimoniale = models.ForeignKey(
        "personaggi.Cerimoniale",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="premi_enigma",
    )
    infusione = models.ForeignKey(
        "personaggi.Infusione",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="premi_enigma",
    )
    quantita = models.PositiveIntegerField(
        default=1,
        help_text="Copie di oggetto o consumabile, oppure punti caratteristica.",
    )
    importo = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Somma di crediti, se il premio è in crediti.",
    )
    ordine = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordine", "created_at"]
        verbose_name = "Premio enigma"
        verbose_name_plural = "Premi enigma"
        constraints = [
            models.CheckConstraint(
                name="enigma_premio_un_tipo",
                check=(
                    Q(
                        tipo="oggetto_base",
                        oggetto_base__isnull=False,
                        tessitura__isnull=True,
                        cerimoniale__isnull=True,
                        infusione__isnull=True,
                    )
                    | Q(
                        tipo="tessitura",
                        oggetto_base__isnull=True,
                        tessitura__isnull=False,
                        cerimoniale__isnull=True,
                        infusione__isnull=True,
                    )
                    | Q(
                        tipo="cerimoniale",
                        oggetto_base__isnull=True,
                        tessitura__isnull=True,
                        cerimoniale__isnull=False,
                        infusione__isnull=True,
                    )
                    | Q(
                        tipo="infusione",
                        oggetto_base__isnull=True,
                        tessitura__isnull=True,
                        cerimoniale__isnull=True,
                        infusione__isnull=False,
                    )
                    | Q(
                        tipo="consumabile",
                        oggetto_base__isnull=True,
                        tessitura__isnull=False,
                        cerimoniale__isnull=True,
                        infusione__isnull=True,
                    )
                    | Q(
                        tipo__in=["crediti_deposito", "crediti_corrente", "punti_caratteristica"],
                        oggetto_base__isnull=True,
                        tessitura__isnull=True,
                        cerimoniale__isnull=True,
                        infusione__isnull=True,
                    )
                ),
            ),
        ]


class EnigmaSessione(models.Model):
    """Tentativi e stato di un personaggio su un enigma. I tentativi sono illimitati."""

    STATO_APERTA = "aperta"
    STATO_ATTIVAZIONE = "attivazione"
    STATO_RISOLTA = "risolta"
    STATO_CHOICES = (
        (STATO_APERTA, "Aperta"),
        (STATO_ATTIVAZIONE, "Attivazione QR"),
        (STATO_RISOLTA, "Risolta"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    personaggio = models.ForeignKey(
        "personaggi.Personaggio",
        on_delete=models.CASCADE,
        related_name="sessioni_enigma",
    )
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="sessioni")
    stato = models.CharField(max_length=16, choices=STATO_CHOICES, default=STATO_APERTA, db_index=True)
    cattura = models.BooleanField(
        default=False,
        help_text="Se vero, le scansioni del personaggio entrano nella sequenza e non attivano l'effetto del QR.",
    )
    premi_assegnati = models.BooleanField(default=False)
    risolta_at = models.DateTimeField(null=True, blank=True)
    esito = models.JSONField(default=dict, blank=True)
    domanda_estratta = models.ForeignKey(
        "personaggi.EnigmaDomanda",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sessioni_estratte",
        help_text="Domanda mostrata quando l'enigma ne estrae una a caso.",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["personaggio", "enigma"], name="uq_enigma_sessione_pg"),
            models.UniqueConstraint(
                fields=["personaggio"],
                condition=Q(cattura=True),
                name="uq_enigma_una_cattura_pg",
            ),
        ]
        verbose_name = "Sessione enigma"
        verbose_name_plural = "Sessioni enigma"

    def __str__(self):
        return f"{self.personaggio_id} / {self.enigma_id} ({self.stato})"


class EnigmaSessionePezzo(models.Model):
    """QR inserito dal giocatore, nell'ordine di scansione."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    sessione = models.ForeignKey(EnigmaSessione, on_delete=models.CASCADE, related_name="inserimenti")
    qr_code = models.ForeignKey(
        "personaggi.QrCode",
        on_delete=models.CASCADE,
        related_name="inserimenti_enigma",
    )
    posizione = models.PositiveIntegerField(default=0)
    attivato = models.BooleanField(default=False)

    class Meta:
        ordering = ["posizione", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["sessione", "qr_code"], name="uq_enigma_inserimento_qr"),
        ]
        verbose_name = "QR inserito nell'enigma"
        verbose_name_plural = "QR inseriti nell'enigma"


class EnigmaErogazione(models.Model):
    """Una volta in cui il premio dell'enigma è stato dato a un personaggio."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="erogazioni")
    personaggio = models.ForeignKey(
        "personaggi.Personaggio",
        on_delete=models.CASCADE,
        related_name="erogazioni_enigma",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Erogazione premio enigma"
        verbose_name_plural = "Erogazioni premio enigma"
