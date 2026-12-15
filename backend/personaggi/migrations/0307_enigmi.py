"""QR Enigma: domanda e sequenza, sessione di risoluzione, premi."""

import uuid

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ("gestione_plot", "0060_evento_raccolta_paypal_pasti"),
        ("personaggi", "0306_propostatecnica_bozza_staff"),
    ]

    operations = [
        migrations.CreateModel(
            name="Enigma",
            fields=[
                (
                    "a_vista_ptr",
                    models.OneToOneField(
                        auto_created=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        parent_link=True,
                        primary_key=True,
                        serialize=False,
                        to="personaggi.a_vista",
                    ),
                ),
                (
                    "tipo",
                    models.CharField(
                        choices=[("domanda", "Domanda"), ("sequenza", "Sequenza")],
                        db_index=True,
                        default="domanda",
                        max_length=16,
                    ),
                ),
                ("testo_successo", models.TextField(blank=True, default="")),
                ("testo_fallimento", models.TextField(blank=True, default="")),
                (
                    "modalita_risposta",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("singola", "Scelta singola"),
                            ("multipla", "Scelta multipla"),
                            ("testo", "Testo libero"),
                        ],
                        default="",
                        help_text="Solo per il tipo domanda.",
                        max_length=16,
                    ),
                ),
                (
                    "ordine_rilevante",
                    models.BooleanField(
                        default=True,
                        help_text="Sequenza: l'ordine di inserimento deve rispettare l'ordine della soluzione.",
                    ),
                ),
                (
                    "modalita_soluzione",
                    models.CharField(
                        blank=True,
                        choices=[("esatta", "Esatta"), ("parziale", "Parziale")],
                        default="",
                        max_length=16,
                    ),
                ),
                (
                    "soglia_parziale",
                    models.PositiveIntegerField(
                        blank=True,
                        help_text="Con soluzione parziale: quanti pezzi della soluzione servono almeno.",
                        null=True,
                    ),
                ),
                (
                    "extra",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("fallisce", "Un QR fuori elenco fa fallire"),
                            ("ignora", "I QR fuori elenco non contano"),
                        ],
                        default="",
                        help_text="Cosa fare dei QR inseriti che non sono nella soluzione.",
                        max_length=16,
                    ),
                ),
                (
                    "missione",
                    models.ForeignKey(
                        blank=True,
                        help_text="Task da segnare risolta quando l'enigma è corretto.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="enigmi",
                        to="gestione_plot.missione",
                    ),
                ),
            ],
            options={
                "verbose_name": "Enigma",
                "verbose_name_plural": "Enigmi",
            },
            bases=("personaggi.a_vista",),
        ),
        migrations.CreateModel(
            name="EnigmaOpzione",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("testo", models.CharField(max_length=500)),
                ("corretta", models.BooleanField(default=False)),
                ("ordine", models.PositiveIntegerField(default=0)),
                (
                    "enigma",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="opzioni", to="personaggi.enigma"),
                ),
            ],
            options={
                "verbose_name": "Opzione enigma",
                "verbose_name_plural": "Opzioni enigma",
                "ordering": ["ordine", "created_at"],
            },
        ),
        migrations.CreateModel(
            name="EnigmaRispostaAccettata",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("testo", models.CharField(max_length=500)),
                ("ordine", models.PositiveIntegerField(default=0)),
                (
                    "enigma",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="risposte_accettate",
                        to="personaggi.enigma",
                    ),
                ),
            ],
            options={
                "verbose_name": "Risposta accettata",
                "verbose_name_plural": "Risposte accettate",
                "ordering": ["ordine", "created_at"],
            },
        ),
        migrations.CreateModel(
            name="EnigmaPezzo",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("ordine", models.PositiveIntegerField(default=0)),
                (
                    "enigma",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="pezzi", to="personaggi.enigma"),
                ),
                (
                    "qr_code",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pezzi_enigma",
                        to="personaggi.qrcode",
                    ),
                ),
            ],
            options={
                "verbose_name": "Pezzo enigma",
                "verbose_name_plural": "Pezzi enigma",
                "ordering": ["ordine", "created_at"],
            },
        ),
        migrations.CreateModel(
            name="EnigmaPremio",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                (
                    "tipo",
                    models.CharField(
                        choices=[
                            ("oggetto_base", "Oggetto"),
                            ("tessitura", "Tessitura"),
                            ("cerimoniale", "Cerimoniale"),
                            ("infusione", "Infusione"),
                        ],
                        max_length=16,
                    ),
                ),
                ("ordine", models.PositiveIntegerField(default=0)),
                (
                    "enigma",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="premi", to="personaggi.enigma"),
                ),
                (
                    "oggetto_base",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="premi_enigma",
                        to="personaggi.oggettobase",
                    ),
                ),
                (
                    "tessitura",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="premi_enigma",
                        to="personaggi.tessitura",
                    ),
                ),
                (
                    "cerimoniale",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="premi_enigma",
                        to="personaggi.cerimoniale",
                    ),
                ),
                (
                    "infusione",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="premi_enigma",
                        to="personaggi.infusione",
                    ),
                ),
            ],
            options={
                "verbose_name": "Premio enigma",
                "verbose_name_plural": "Premi enigma",
                "ordering": ["ordine", "created_at"],
            },
        ),
        migrations.CreateModel(
            name="EnigmaSessione",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                (
                    "stato",
                    models.CharField(
                        choices=[
                            ("aperta", "Aperta"),
                            ("attivazione", "Attivazione QR"),
                            ("risolta", "Risolta"),
                        ],
                        db_index=True,
                        default="aperta",
                        max_length=16,
                    ),
                ),
                (
                    "cattura",
                    models.BooleanField(
                        default=False,
                        help_text="Se vero, le scansioni del personaggio entrano nella sequenza e non attivano l'effetto del QR.",
                    ),
                ),
                ("premi_assegnati", models.BooleanField(default=False)),
                ("risolta_at", models.DateTimeField(blank=True, null=True)),
                ("esito", models.JSONField(blank=True, default=dict)),
                (
                    "enigma",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="sessioni", to="personaggi.enigma"),
                ),
                (
                    "personaggio",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="sessioni_enigma",
                        to="personaggi.personaggio",
                    ),
                ),
            ],
            options={
                "verbose_name": "Sessione enigma",
                "verbose_name_plural": "Sessioni enigma",
            },
        ),
        migrations.CreateModel(
            name="EnigmaSessionePezzo",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("posizione", models.PositiveIntegerField(default=0)),
                ("attivato", models.BooleanField(default=False)),
                (
                    "qr_code",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="inserimenti_enigma",
                        to="personaggi.qrcode",
                    ),
                ),
                (
                    "sessione",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="inserimenti",
                        to="personaggi.enigmasessione",
                    ),
                ),
            ],
            options={
                "verbose_name": "QR inserito nell'enigma",
                "verbose_name_plural": "QR inseriti nell'enigma",
                "ordering": ["posizione", "created_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="enigmapezzo",
            constraint=models.UniqueConstraint(fields=("enigma", "qr_code"), name="uq_enigma_pezzo_qr"),
        ),
        migrations.AddConstraint(
            model_name="enigmasessione",
            constraint=models.UniqueConstraint(fields=("personaggio", "enigma"), name="uq_enigma_sessione_pg"),
        ),
        migrations.AddConstraint(
            model_name="enigmasessione",
            constraint=models.UniqueConstraint(
                condition=Q(("cattura", True)),
                fields=("personaggio",),
                name="uq_enigma_una_cattura_pg",
            ),
        ),
        migrations.AddConstraint(
            model_name="enigmasessionepezzo",
            constraint=models.UniqueConstraint(fields=("sessione", "qr_code"), name="uq_enigma_inserimento_qr"),
        ),
        migrations.AddConstraint(
            model_name="enigmapremio",
            constraint=models.CheckConstraint(
                check=Q(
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
                ),
                name="enigma_premio_un_tipo",
            ),
        ),
    ]
