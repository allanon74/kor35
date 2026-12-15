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

    tipo = models.CharField(max_length=16, choices=TIPO_CHOICES, default=TIPO_DOMANDA, db_index=True)
    testo_successo = models.TextField(blank=True, default="")
    testo_fallimento = models.TextField(blank=True, default="")

    modalita_risposta = models.CharField(
        max_length=16,
        choices=RISPOSTA_CHOICES,
        blank=True,
        default="",
        help_text="Solo per il tipo domanda.",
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


class EnigmaOpzione(models.Model):
    """Voce di una domanda a scelta. `corretta` non esce verso il giocatore."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="opzioni")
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
    TIPO_CHOICES = (
        (TIPO_OGGETTO, "Oggetto"),
        (TIPO_TESSITURA, "Tessitura"),
        (TIPO_CERIMONIALE, "Cerimoniale"),
        (TIPO_INFUSIONE, "Infusione"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sync_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    enigma = models.ForeignKey(Enigma, on_delete=models.CASCADE, related_name="premi")
    tipo = models.CharField(max_length=16, choices=TIPO_CHOICES)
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
