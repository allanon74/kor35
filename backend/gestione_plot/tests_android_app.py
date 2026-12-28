from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from gestione_plot.models import ConfigurazioneSito
from personaggi.models import (
    CAMPAGNA_ROLE_MASTER,
    CAMPAGNA_ROLE_PLAYER,
    CAMPAGNA_ROLE_STAFFER,
    Campagna,
    CampagnaUtente,
)


User = get_user_model()


class AndroidAppPublishTests(APITestCase):
    def setUp(self):
        self.campagna = Campagna.objects.create(nome="Kor35 APK Test", slug="kor35-apk-test")
        self.player = User.objects.create_user(username="apk_player", password="x")
        self.staffer = User.objects.create_user(username="apk_staffer", password="x")
        self.master = User.objects.create_user(username="apk_master", password="x")
        CampagnaUtente.objects.create(
            campagna=self.campagna, user=self.player, ruolo=CAMPAGNA_ROLE_PLAYER, attivo=True
        )
        CampagnaUtente.objects.create(
            campagna=self.campagna, user=self.staffer, ruolo=CAMPAGNA_ROLE_STAFFER, attivo=True
        )
        CampagnaUtente.objects.create(
            campagna=self.campagna, user=self.master, ruolo=CAMPAGNA_ROLE_MASTER, attivo=True
        )
        self.player_token = Token.objects.create(user=self.player)
        self.staffer_token = Token.objects.create(user=self.staffer)
        self.master_token = Token.objects.create(user=self.master)
        self.config = ConfigurazioneSito.get_config()
        self.config.android_apk_download = ConfigurazioneSito.ANDROID_APK_DOWNLOAD_OFF
        self.config.android_apk_version_name = ""
        self.config.android_apk_version_code = 0
        self.config.save()

    def _auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

    def _upload(self):
        apk = SimpleUploadedFile(
            "kor35.apk",
            b"PK\x03\x04fake-apk",
            content_type="application/vnd.android.package-archive",
        )
        self._auth(self.master_token)
        return self.client.post(
            "/api/plot/api/staff/android-app/",
            {
                "apk": apk,
                "version_name": "1.1.0",
                "version_code": "2",
                "download_mode": "all",
            },
            format="multipart",
        )

    def test_upload_e_download_pubblico(self):
        res = self._upload()
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data["version_code"], 2)
        self.client.credentials()
        manifest = self.client.get("/api/plot/api/android-app/")
        self.assertEqual(manifest.status_code, 200)
        self.assertTrue(manifest.data["available"])
        download = self.client.get("/api/plot/api/android-app/download/")
        self.assertEqual(download.status_code, 200)
        self.assertIn("kor35-android.apk", download["Content-Disposition"])
        ticket = self.client.get("/api/plot/api/android-app/ticket/")
        self.assertEqual(ticket.status_code, 200)
        ticket_download = self.client.get(ticket.data["download_url"])
        self.assertEqual(ticket_download.status_code, 200)

    def test_download_solo_staff(self):
        self._upload()
        self._auth(self.master_token)
        patch = self.client.patch(
            "/api/plot/api/staff/android-app/",
            {"download_mode": "staff"},
            format="json",
        )
        self.assertEqual(patch.status_code, 200)
        self.client.credentials()
        anon = self.client.get("/api/plot/api/android-app/")
        self.assertFalse(anon.data["available"])
        self.assertEqual(self.client.get("/api/plot/api/android-app/download/").status_code, 404)
        self._auth(self.player_token)
        player = self.client.get("/api/plot/api/android-app/")
        self.assertFalse(player.data["available"])
        self._auth(self.staffer_token)
        staff = self.client.get("/api/plot/api/android-app/")
        self.assertTrue(staff.data["available"])
        self.assertEqual(self.client.get("/api/plot/api/android-app/download/").status_code, 200)
        self.client.credentials()
        ticket = self.client.get("/api/plot/api/android-app/ticket/")
        self.assertEqual(ticket.status_code, 404)
        self._auth(self.staffer_token)
        ticket = self.client.get("/api/plot/api/android-app/ticket/")
        self.assertEqual(ticket.status_code, 200)
        self.client.credentials()
        self.assertEqual(self.client.get(ticket.data["download_url"]).status_code, 200)

    def test_download_spento(self):
        self._upload()
        self._auth(self.master_token)
        self.client.patch(
            "/api/plot/api/staff/android-app/",
            {"download_mode": "off"},
            format="json",
        )
        self.client.credentials()
        manifest = self.client.get("/api/plot/api/android-app/")
        self.assertFalse(manifest.data["available"])
        self.assertEqual(self.client.get("/api/plot/api/android-app/download/").status_code, 404)

    def test_staffer_non_puo_pubblicare(self):
        self._auth(self.staffer_token)
        res = self.client.patch(
            "/api/plot/api/staff/android-app/",
            {"download_mode": "all"},
            format="json",
        )
        self.assertEqual(res.status_code, 403)
