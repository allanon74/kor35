"""Bozza staff appesa alla proposta tecnica, senza pubblicare la tecnica."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("personaggi", "0305_propostatecnica_note"),
    ]

    operations = [
        migrations.AddField(
            model_name="propostatecnica",
            name="bozza_staff",
            field=models.JSONField(
                blank=True,
                help_text=(
                    "Payload dell'editor staff appeso alla proposta. Non è una tecnica: "
                    "finché resta qui non è acquistabile e non compare in scheda."
                ),
                null=True,
                verbose_name="Bozza staff",
            ),
        ),
        migrations.AddField(
            model_name="propostatecnica",
            name="bozza_staff_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="Bozza staff aggiornata il",
            ),
        ),
    ]
