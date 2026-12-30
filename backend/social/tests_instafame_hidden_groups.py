"""Gruppi InstaFame nascosti: creazione giocatore, inviti, visibilità staff."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from personaggi.models import (
    CAMPAGNA_ROLE_STAFFER,
    Campagna,
    CampagnaUtente,
    Personaggio,
)
from social.models import SocialGroup, SocialGroupMembership
from social.views import SocialGroupViewSet, SocialNotificationsView


class InstafameHiddenGroupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.campagna = Campagna.objects.filter(slug="kor35").first() or Campagna.objects.create(
            slug="kor35", nome="KOR35", attiva=True, is_default=True
        )
        cls.owner_user = User.objects.create_user(username="hid_owner", password="x")
        cls.invitee_user = User.objects.create_user(username="hid_invitee", password="x")
        cls.outsider_user = User.objects.create_user(username="hid_outsider", password="x")
        cls.django_staff = User.objects.create_user(username="hid_dstaff", password="x", is_staff=True)
        cls.campaign_staff = User.objects.create_user(username="hid_cstaff", password="x")
        CampagnaUtente.objects.update_or_create(
            user=cls.campaign_staff,
            campagna=cls.campagna,
            defaults={"ruolo": CAMPAGNA_ROLE_STAFFER, "attivo": True},
        )
        cls.owner = Personaggio.objects.create(
            nome="Owner Hidden", proprietario=cls.owner_user, campagna=cls.campagna
        )
        cls.invitee = Personaggio.objects.create(
            nome="Invitee Hidden", proprietario=cls.invitee_user, campagna=cls.campagna
        )
        cls.outsider = Personaggio.objects.create(
            nome="Outsider Hidden", proprietario=cls.outsider_user, campagna=cls.campagna
        )
        cls.staff_pg = Personaggio.objects.create(
            nome="Django Staff Hidden", proprietario=cls.django_staff, campagna=cls.campagna
        )
        cls.campaign_staff_pg = Personaggio.objects.create(
            nome="Campaign Staff Hidden", proprietario=cls.campaign_staff, campagna=cls.campagna
        )

    def _auth(self, user, request):
        request.META["HTTP_X_CAMPAGNA"] = "kor35"
        force_authenticate(request, user=user)
        return request

    def _list(self, user, personaggio):
        factory = APIRequestFactory()
        request = self._auth(user, factory.get(f"/api/social/groups/?personaggio_id={personaggio.id}"))
        response = SocialGroupViewSet.as_view({"get": "list"})(request)
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        data = response.data
        items = data.get("results", data) if isinstance(data, dict) else data
        return {row["id"] for row in items}

    def _create_hidden(self, user, personaggio, nome="Circolo segreto"):
        factory = APIRequestFactory()
        request = self._auth(
            user,
            factory.post(
                f"/api/social/groups/?personaggio_id={personaggio.id}",
                {
                    "nome": nome,
                    "descrizione": "solo invitati",
                    "is_hidden": True,
                    "requires_approval": False,
                },
                format="json",
            ),
        )
        response = SocialGroupViewSet.as_view({"post": "create"})(request)
        self.assertEqual(response.status_code, 201, getattr(response, "data", None))
        return response.data

    def _detail(self, user, personaggio, group_id):
        factory = APIRequestFactory()
        request = self._auth(
            user, factory.get(f"/api/social/groups/{group_id}/?personaggio_id={personaggio.id}")
        )
        return SocialGroupViewSet.as_view({"get": "retrieve"})(request, pk=str(group_id))

    def _action(self, user, personaggio, group_id, action, data=None):
        factory = APIRequestFactory()
        request = self._auth(
            user,
            factory.post(
                f"/api/social/groups/{group_id}/{action}/?personaggio_id={personaggio.id}",
                data or {},
                format="json",
            ),
        )
        view = SocialGroupViewSet.as_view({"post": action})
        return view(request, pk=str(group_id))

    def test_player_creates_hidden_group_invisible_to_outsiders(self):
        created = self._create_hidden(self.owner_user, self.owner)
        group_id = created["id"]
        self.assertTrue(created["is_hidden"])
        self.assertTrue(created["requires_approval"])

        self.assertIn(group_id, self._list(self.owner_user, self.owner))
        self.assertNotIn(group_id, self._list(self.outsider_user, self.outsider))
        self.assertEqual(self._detail(self.outsider_user, self.outsider, group_id).status_code, 404)

        self.assertIn(group_id, self._list(self.django_staff, self.staff_pg))
        self.assertIn(group_id, self._list(self.campaign_staff, self.campaign_staff_pg))

    def test_invitee_sees_hidden_group_and_can_accept(self):
        created = self._create_hidden(self.owner_user, self.owner, nome="Inviti nascosti")
        group_id = created["id"]

        invite = self._action(
            self.owner_user,
            self.owner,
            group_id,
            "invite",
            {"personaggio_target_id": self.invitee.id},
        )
        self.assertEqual(invite.status_code, 200, getattr(invite, "data", None))
        self.assertEqual(invite.data["status"], "INVITED")

        self.assertIn(group_id, self._list(self.invitee_user, self.invitee))
        self.assertEqual(self._detail(self.invitee_user, self.invitee, group_id).status_code, 200)
        self.assertNotIn(group_id, self._list(self.outsider_user, self.outsider))

        accept = self._action(self.invitee_user, self.invitee, group_id, "accept_invite")
        self.assertEqual(accept.status_code, 200, getattr(accept, "data", None))
        self.assertEqual(accept.data["status"], "ACTIVE")
        membership = SocialGroupMembership.objects.get(group_id=group_id, personaggio=self.invitee)
        self.assertEqual(membership.status, "ACTIVE")

    def test_decline_hides_group_again_and_join_is_blocked(self):
        created = self._create_hidden(self.owner_user, self.owner, nome="Rifiuto invito")
        group_id = created["id"]
        self._action(
            self.owner_user,
            self.owner,
            group_id,
            "invite",
            {"personaggio_target_id": self.invitee.id},
        )
        decline = self._action(self.invitee_user, self.invitee, group_id, "decline_invite")
        self.assertEqual(decline.status_code, 200, getattr(decline, "data", None))
        self.assertNotIn(group_id, self._list(self.invitee_user, self.invitee))

        join = self._action(self.outsider_user, self.outsider, group_id, "request_join")
        self.assertEqual(join.status_code, 404)

        public = SocialGroup.objects.create(nome="Pubblico", is_hidden=False, creatore=self.owner)
        SocialGroupMembership.objects.create(
            group=public, personaggio=self.owner, ruolo="ADMIN", status="ACTIVE"
        )
        factory = APIRequestFactory()
        request = self._auth(
            self.outsider_user,
            factory.post(
                f"/api/social/groups/{public.id}/request_join/?personaggio_id={self.outsider.id}",
                {},
                format="json",
            ),
        )
        public_join = SocialGroupViewSet.as_view({"post": "request_join"})(request, pk=str(public.id))
        self.assertEqual(public_join.status_code, 200, getattr(public_join, "data", None))

    def test_invite_appears_in_social_notifications(self):
        created = self._create_hidden(self.owner_user, self.owner, nome="Notifica invito")
        group_id = created["id"]
        self._action(
            self.owner_user,
            self.owner,
            group_id,
            "invite",
            {"personaggio_target_id": self.invitee.id},
        )
        factory = APIRequestFactory()
        request = self._auth(
            self.invitee_user,
            factory.get(f"/api/social/notifications/?personaggio_id={self.invitee.id}"),
        )
        response = SocialNotificationsView.as_view()(request)
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        kinds = {row["kind"] for row in response.data.get("results", [])}
        self.assertIn("group_invite", kinds)
        invite_row = next(row for row in response.data["results"] if row["kind"] == "group_invite")
        self.assertEqual(invite_row["group_id"], group_id)
        self.assertIn(f"gruppo={group_id}", invite_row["link"])

    def test_campaign_staff_can_read_hidden_group_posts(self):
        created = self._create_hidden(self.owner_user, self.owner, nome="Staff vede post")
        group_id = created["id"]
        factory = APIRequestFactory()
        request = self._auth(
            self.campaign_staff,
            factory.get(f"/api/social/groups/{group_id}/posts/?personaggio_id={self.campaign_staff_pg.id}"),
        )
        response = SocialGroupViewSet.as_view({"get": "posts"})(request, pk=str(group_id))
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
