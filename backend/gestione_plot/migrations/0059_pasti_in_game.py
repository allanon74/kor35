import uuid

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("personaggi", "0305_propostatecnica_note"),
        ("gestione_plot", "0058_evento_archiviato_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="evento",
            name="pasti_in_game_attivi",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Se attivo, i giocatori iscritti vedono la sezione pasti sulla pagina iniziale "
                    "finché il giorno di fine evento non è passato."
                ),
                verbose_name="Pasti in game attivi",
            ),
        ),
        migrations.AddField(
            model_name="evento",
            name="pasti_in_game_testo",
            field=models.TextField(
                blank=True,
                help_text="Istruzioni mostrate ai giocatori insieme all'elenco pasti e al disclaimer.",
                verbose_name="Testo pasti in game",
            ),
        ),
        migrations.CreateModel(
            name="EventoPastoInGame",
            fields=[
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("nome", models.CharField(max_length=160)),
                (
                    "costo_euro",
                    models.DecimalField(
                        decimal_places=2,
                        default=0,
                        max_digits=8,
                        validators=[django.core.validators.MinValueValidator(0)],
                        verbose_name="Costo (EUR)",
                    ),
                ),
                ("ordine", models.PositiveIntegerField(default=0)),
                (
                    "attiva",
                    models.BooleanField(
                        default=True,
                        help_text="Se disattivo, il pasto non è più selezionabile ma resta sulle adesioni già registrate.",
                    ),
                ),
                (
                    "evento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pasti_in_game",
                        to="gestione_plot.evento",
                    ),
                ),
            ],
            options={
                "verbose_name": "Pasto in game",
                "verbose_name_plural": "Pasti in game",
                "ordering": ["ordine", "nome"],
            },
        ),
        migrations.CreateModel(
            name="AdesionePastiInGame",
            fields=[
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "metodo_pagamento",
                    models.CharField(
                        choices=[
                            ("PAYPAL", "Trasferimento PayPal"),
                            ("CONTANTI", "Contanti all'evento"),
                            ("ALTRO", "Altro"),
                        ],
                        max_length=12,
                        verbose_name="Metodo di pagamento",
                    ),
                ),
                (
                    "metodo_altro",
                    models.CharField(
                        blank=True,
                        help_text="Compilato solo se il metodo è «Altro».",
                        max_length=200,
                        verbose_name="Altro metodo",
                    ),
                ),
                (
                    "note",
                    models.TextField(
                        blank=True,
                        help_text="Allergie, intolleranze o altre indicazioni del partecipante.",
                        verbose_name="Note",
                    ),
                ),
                (
                    "evento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="adesioni_pasti",
                        to="gestione_plot.evento",
                    ),
                ),
                (
                    "personaggio",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="adesioni_pasti_in_game",
                        to="personaggi.personaggio",
                    ),
                ),
                (
                    "utente",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="adesioni_pasti_in_game",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Adesione pasti in game",
                "verbose_name_plural": "Adesioni pasti in game",
                "ordering": ["utente__username"],
            },
        ),
        migrations.CreateModel(
            name="AdesionePastoScelta",
            fields=[
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "adesione",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="scelte",
                        to="gestione_plot.adesionepastiingame",
                    ),
                ),
                (
                    "pasto",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="scelte",
                        to="gestione_plot.eventopastoingame",
                    ),
                ),
            ],
            options={
                "verbose_name": "Scelta pasto in game",
                "verbose_name_plural": "Scelte pasti in game",
            },
        ),
        migrations.AddConstraint(
            model_name="adesionepastiingame",
            constraint=models.UniqueConstraint(
                fields=("evento", "utente"),
                name="uq_adesione_pasti_evento_utente",
            ),
        ),
        migrations.AddConstraint(
            model_name="adesionepastoscelta",
            constraint=models.UniqueConstraint(
                fields=("adesione", "pasto"),
                name="uq_adesione_pasto_scelta",
            ),
        ),
    ]
