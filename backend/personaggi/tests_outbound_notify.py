"""Canali esterni (Telegram, email, push) non devono bloccare se non c'è rete."""
from __future__ import annotations

import time
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from personaggi.notify import get_or_create_preferenze, notify_user
from personaggi.outbound_net import external_channels_allowed, run_bounded


class OutboundNotifyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="out_user", password="x", email="out@example.com"
        )

    @override_settings(KOR35_OUTBOUND_NOTIFY="off")
    @patch("personaggi.notify._send_email", return_value=1)
    @patch("personaggi.notify._send_telegram", return_value=1)
    @patch("personaggi.notify._send_webpush", return_value=1)
    def test_off_non_chiama_i_canali(self, mock_wp, mock_tg, mock_email):
        prefs = get_or_create_preferenze(self.user)
        prefs.set_canale("telegram", "messaggi", True)
        prefs.set_canale("email", "messaggi", True)
        prefs.telegram_chat_id = "99"
        prefs.save()
        n = notify_user(self.user, category="messaggi", head="H", body="B")
        self.assertEqual(n, 0)
        mock_wp.assert_not_called()
        mock_tg.assert_not_called()
        mock_email.assert_not_called()

    @override_settings(KOR35_OUTBOUND_NOTIFY="on")
    def test_on_resta_abilitato_anche_nei_test(self):
        self.assertTrue(external_channels_allowed())

    def test_run_bounded_non_aspetta_un_hang(self):
        def _hang():
            time.sleep(2)
            return "tardi"

        with patch("personaggi.outbound_net.note_outbound_failure") as mark:
            value, err = run_bounded(_hang, 0.2)
        self.assertIsNone(value)
        self.assertIsInstance(err, TimeoutError)
        mark.assert_called_once()
