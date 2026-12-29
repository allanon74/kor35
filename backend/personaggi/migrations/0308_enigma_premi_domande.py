"""Enigmi: più domande, limiti di premio, riordino e premi cumulativi."""

import uuid

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


def _crea_domande_legacy(apps, schema_editor):
    Enigma = apps.get_model("personaggi", "Enigma")
    EnigmaDomanda = apps.get_model("personaggi", "EnigmaDomanda")
    EnigmaOpzione = apps.get_model("personaggi", "EnigmaOpzione")
    EnigmaRispostaAccettata = apps.get_model("personaggi", "EnigmaRispostaAccettata")
    for enigma in Enigma.objects.filter(tipo="domanda"):
        domanda = EnigmaDomanda.objects.create(
            enigma=enigma,
            testo=enigma.testo or "",
            modalita_risposta=enigma.modalita_risposta or "singola",
            ordine=0,
        )
        # Il testo della domanda passa sulla domanda, così il giocatore non lo vede due volte.
        if enigma.testo:
            enigma.testo = ""
            enigma.save(update_fields=["testo"])
        EnigmaOpzione.objects.filter(enigma=enigma, domanda__isnull=True).update(domanda=domanda)
        EnigmaRispostaAccettata.objects.filter(enigma=enigma, domanda__isnull=True).update(domanda=domanda)
    EnigmaSessione = apps.get_model("personaggi", "EnigmaSessione")
    EnigmaErogazione = apps.get_model("personaggi", "EnigmaErogazione")
    for sessione in EnigmaSessione.objects.filter(premi_assegnati=True):
        EnigmaErogazione.objects.create(enigma_id=sessione.enigma_id, personaggio_id=sessione.personaggio_id)


class Migration(migrations.Migration):

    dependencies = [
        ("personaggi", "0307_enigmi"),
    ]

    operations = [
        migrations.AlterField(
            model_name="enigma",
            name="modalita_risposta",
            field=models.CharField(
                blank=True,
                choices=[
                    ("singola", "Scelta singola"),
                    ("multipla", "Scelta multipla"),
                    ("testo", "Testo libero"),
                ],
                default="",
                help_text="Copia della prima domanda, per i record creati prima delle domande multiple.",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="enigma",
            name="modalita_domande",
            field=models.CharField(
                choices=[
                    ("caso", "Una domanda estratta a caso"),
                    ("una", "Basta una risposta giusta"),
                    ("tutte", "Servono tutte le risposte giuste"),
                ],
                default="tutte",
                help_text="Come si considera risolto un enigma con più domande.",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="enigma",
            name="riordino_su_dispositivo",
            field=models.BooleanField(
                default=False,
                help_text="Sequenza: se falso, un ordine sbagliato obbliga a riscansionare tutti i QR.",
            ),
        ),
        migrations.AddField(
            model_name="enigma",
            name="premi_illimitati",
            field=models.BooleanField(
                default=False,
                help_text="Se vero, ogni soluzione corretta può ricevere il premio.",
            ),
        ),
        migrations.AddField(
            model_name="enigma",
            name="premi_massimi",
            field=models.PositiveIntegerField(
                default=1,
                help_text="Quante erogazioni del premio sono ammesse. Default: solo il primo risolutore.",
            ),
        ),
        migrations.AddField(
            model_name="enigma",
            name="rigenerazione",
            field=models.CharField(
                choices=[
                    ("nessuna", "Nessuna rigenerazione"),
                    ("globale", "Una finestra per tutto l'enigma"),
                    ("personaggio", "Una finestra per ogni personaggio"),
                ],
                default="nessuna",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="enigma",
            name="rigenerazione_ore",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Ore della finestra di rigenerazione.",
                null=True,
            ),
        ),
        migrations.CreateModel(
            name="EnigmaDomanda",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                ("testo", models.TextField(blank=True, default="")),
                (
                    "modalita_risposta",
                    models.CharField(
                        choices=[
                            ("singola", "Scelta singola"),
                            ("multipla", "Scelta multipla"),
                            ("testo", "Testo libero"),
                        ],
                        max_length=16,
                    ),
                ),
                ("ordine", models.PositiveIntegerField(default=0)),
                (
                    "enigma",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="domande",
                        to="personaggi.enigma",
                    ),
                ),
            ],
            options={
                "verbose_name": "Domanda enigma",
                "verbose_name_plural": "Domande enigma",
                "ordering": ["ordine", "created_at"],
            },
        ),
        migrations.AddField(
            model_name="enigmaopzione",
            name="domanda",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="opzioni",
                to="personaggi.enigmadomanda",
            ),
        ),
        migrations.AddField(
            model_name="enigmarispostaaccettata",
            name="domanda",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="risposte_accettate",
                to="personaggi.enigmadomanda",
            ),
        ),
        migrations.CreateModel(
            name="EnigmaErogazione",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sync_id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, unique=True)),
                (
                    "enigma",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="erogazioni",
                        to="personaggi.enigma",
                    ),
                ),
                (
                    "personaggio",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="erogazioni_enigma",
                        to="personaggi.personaggio",
                    ),
                ),
            ],
            options={
                "verbose_name": "Erogazione premio enigma",
                "verbose_name_plural": "Erogazioni premio enigma",
                "ordering": ["-created_at"],
            },
        ),
        migrations.RunPython(_crea_domande_legacy, migrations.RunPython.noop),
        migrations.AddField(
            model_name="enigmapremio",
            name="quantita",
            field=models.PositiveIntegerField(
                default=1,
                help_text="Copie di oggetto o consumabile, oppure punti caratteristica.",
            ),
        ),
        migrations.AddField(
            model_name="enigmapremio",
            name="importo",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Somma di crediti, se il premio è in crediti.",
                max_digits=12,
                null=True,
            ),
        ),
        migrations.AlterField(
            model_name="enigmapremio",
            name="tipo",
            field=models.CharField(
                choices=[
                    ("oggetto_base", "Oggetto"),
                    ("tessitura", "Tessitura"),
                    ("cerimoniale", "Cerimoniale"),
                    ("infusione", "Infusione"),
                    ("consumabile", "Consumabile"),
                    ("crediti_deposito", "Crediti di deposito"),
                    ("crediti_corrente", "Crediti correnti"),
                    ("punti_caratteristica", "Punti caratteristica"),
                ],
                max_length=32,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="enigmapremio",
            name="enigma_premio_un_tipo",
        ),
        migrations.AddConstraint(
            model_name="enigmapremio",
            constraint=models.CheckConstraint(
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
        ),
        migrations.AddField(
            model_name="enigmasessione",
            name="domanda_estratta",
            field=models.ForeignKey(
                blank=True,
                help_text="Domanda mostrata quando l'enigma ne estrae una a caso.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="sessioni_estratte",
                to="personaggi.enigmadomanda",
            ),
        ),
    ]
