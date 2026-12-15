from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gestione_plot", "0059_pasti_in_game"),
    ]

    operations = [
        migrations.AddField(
            model_name="evento",
            name="pasti_in_game_paypal_url",
            field=models.CharField(
                blank=True,
                help_text=(
                    "Link della raccolta creata su PayPal dal giocatore che organizza i pasti "
                    "(Pool o PayPal.Me). È separata dall'account usato per le iscrizioni all'evento."
                ),
                max_length=500,
                verbose_name="Link raccolta fondi PayPal",
            ),
        ),
    ]
