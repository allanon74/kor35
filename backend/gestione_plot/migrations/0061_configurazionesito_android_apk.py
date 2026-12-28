from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gestione_plot", "0060_evento_raccolta_paypal_pasti"),
    ]

    operations = [
        migrations.AddField(
            model_name="configurazionesito",
            name="android_apk_download",
            field=models.CharField(
                choices=[
                    ("off", "Non pubblicare"),
                    ("staff", "Solo staff"),
                    ("all", "Tutti"),
                ],
                default="off",
                help_text="Chi può scaricare la shell Android dalla pagina wiki /android.",
                max_length=8,
                verbose_name="Download APK Android",
            ),
        ),
        migrations.AddField(
            model_name="configurazionesito",
            name="android_apk_version_name",
            field=models.CharField(
                blank=True,
                default="",
                max_length=32,
                verbose_name="Versione APK Android (nome)",
            ),
        ),
        migrations.AddField(
            model_name="configurazionesito",
            name="android_apk_version_code",
            field=models.PositiveIntegerField(
                default=0,
                help_text="Confrontato con versionCode dell'app installata.",
                verbose_name="Versione APK Android (codice)",
            ),
        ),
        migrations.AddField(
            model_name="configurazionesito",
            name="android_apk_file",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="android-apps/",
                verbose_name="File APK Android",
            ),
        ),
        migrations.AddField(
            model_name="configurazionesito",
            name="android_apk_updated_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="Ultimo caricamento APK Android",
            ),
        ),
    ]
