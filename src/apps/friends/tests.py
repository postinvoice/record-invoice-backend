from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework import status
from django.contrib.auth import get_user_model
from apps.account.models import Organization, OrganizationMember
from apps.friends.models import FriendGroup, FriendExpense, FriendInvitation, FriendMember

User = get_user_model()


class FriendExpenseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", email="test@example.com", password="password123")
        self.org = Organization.objects.create(name="Test Org", user=self.user, created_by=self.user)
        OrganizationMember.objects.create(user=self.user, organization=self.org, role="ADMIN")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_create_friend_expense_with_null_group(self):
        payload = {
            "group": None,
            "paid_by": None,
            "description": "Matka biryani panir tikka",
            "category": "",
            "amount": "470.00",
            "expense_date": "2026-09-17",
            "is_private": False,
            "notes": "",
            "participants": [],
            "split_type": "EQUAL",
            "splits": []
        }
        response = self.client.post("/api/friends/expenses/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["description"], "Matka biryani panir tikka")
        self.assertIsNone(response.data["group"])
        self.assertIsNone(response.data["paid_by"])

    def test_create_friend_expenses_bulk_list(self):
        payload = [
            {
                "group": None,
                "paid_by": None,
                "description": "Item 1",
                "category": "Food",
                "amount": "100.00",
                "expense_date": "2026-09-17",
                "is_private": False,
                "notes": "",
                "participants": [],
                "split_type": "EQUAL",
                "splits": []
            },
            {
                "group": None,
                "paid_by": None,
                "description": "Item 2",
                "category": "Travel",
                "amount": "200.00",
                "expense_date": "2026-09-17",
                "is_private": False,
                "notes": "",
                "participants": [],
                "split_type": "EQUAL",
                "splits": []
            }
        ]
        response = self.client.post("/api/friends/expenses/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
    def test_create_friend_expense_with_floating_splits(self):
        group = FriendGroup.objects.create(name="Trek Group", user=self.user, created_by=self.user)
        from apps.friends.models import FriendMember
        m1 = FriendMember.objects.create(group=group, name="Alice", user=self.user, is_active=True)
        m2 = FriendMember.objects.create(group=group, name="Bob", user=self.user, is_active=True)
        m3 = FriendMember.objects.create(group=group, name="Charlie", user=self.user, is_active=True)


        payload = {
            "group": group.id,
            "paid_by": m1.id,
            "description": "Lunch at Kathmandu",
            "category": "Food",
            "amount": "1000.00",
            "expense_date": "2026-09-27",
            "is_private": False,
            "notes": "",
            "split_type": "EQUAL",
            "splits": [
                {"friend": m1.id, "value": 1000.0 / 3.0},
                {"friend": m2.id, "value": 1000.0 / 3.0},
                {"friend": m3.id, "value": 1000.0 / 3.0},
            ]
        }
        response = self.client.post("/api/friends/expenses/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["amount"], "1000.00")
        self.assertEqual(len(response.data["shares"]), 3)
        total_shares = sum(float(s["share_amount"]) for s in response.data["shares"])
        self.assertAlmostEqual(total_shares, 1000.0, places=2)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
)
class FriendInvitationNoAccountTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="StrongPassword123!",
            name="Owner User",
        )
        self.group = FriendGroup.objects.create(
            name="Weekend Trip",
            user=self.owner,
            created_by=self.owner,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        mail.outbox.clear()

    def test_add_multiple_members_without_account_sends_unique_email_invitations(self):
        with self.captureOnCommitCallbacks(execute=True):
            res1 = self.client.post(
                "/api/friends/members/",
                {"group": self.group.id, "name": "NoAccount One", "email": "noacc1@example.com"},
                format="json",
            )
            self.assertEqual(res1.status_code, status.HTTP_201_CREATED, res1.data)
            self.assertFalse(res1.data["has_account"])
            self.assertEqual(res1.data["invitation_status"], "PENDING")
            self.assertEqual(res1.data["invitation"]["status"], "sent")
            self.assertTrue(res1.data["invitation"]["queued"])
            self.assertFalse(res1.data["invitation"]["has_account"])

            res2 = self.client.post(
                "/api/friends/members/",
                {"group": self.group.id, "email": "noacc2@example.com"},
                format="json",
            )
            self.assertEqual(res2.status_code, status.HTTP_201_CREATED, res2.data)
            self.assertEqual(res2.data["name"], "noacc2")
            self.assertFalse(res2.data["has_account"])
            self.assertEqual(res2.data["invitation"]["status"], "sent")

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, ["noacc1@example.com"])
        self.assertEqual(mail.outbox[1].to, ["noacc2@example.com"])
        self.assertIn("has_account=0", mail.outbox[0].body)
        self.assertIn("Create a free account", mail.outbox[0].body)

        inv1 = FriendInvitation.objects.get(email="noacc1@example.com")
        inv2 = FriendInvitation.objects.get(email="noacc2@example.com")
        self.assertNotEqual(inv1.token, inv2.token)
        self.assertIsNone(inv1.invited_user)

    def test_invitation_email_is_queued_via_celery_task(self):
        with patch("apps.friends.tasks.send_friend_invitation_email_task.delay") as mock_delay:
            with self.captureOnCommitCallbacks(execute=True):
                res = self.client.post(
                    "/api/friends/invitations/",
                    {"group": self.group.id, "email": "queued@example.com"},
                    format="json",
                )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
            inv = FriendInvitation.objects.get(email="queued@example.com")
            mock_delay.assert_called_once_with(inv.id)

    def test_invite_endpoint_without_account_resend_and_validation(self):
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(
                "/api/friends/invitations/",
                {
                    "group": self.group.id,
                    "emails": ["guest@example.com", "bad-email", "owner@example.com"],
                    "message": "Join our Pokhara trip!",
                },
                format="json",
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        self.assertEqual(res.data["sent_count"], 1)
        by_email = {item["email"]: item for item in res.data["invitations"]}
        self.assertEqual(by_email["guest@example.com"]["status"], "sent")
        self.assertFalse(by_email["guest@example.com"]["has_account"])
        self.assertEqual(by_email["bad-email"]["status"], "invalid")
        self.assertEqual(by_email["owner@example.com"]["status"], "invalid")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Join our Pokhara trip!", mail.outbox[0].body)

        # Duplicate invite without resend returns pending and sends no new email
        with self.captureOnCommitCallbacks(execute=True):
            dup = self.client.post(
                "/api/friends/invitations/",
                {"group": self.group.id, "email": "guest@example.com"},
                format="json",
            )
        self.assertEqual(dup.status_code, status.HTTP_200_OK)
        self.assertEqual(dup.data["invitations"][0]["status"], "pending")
        self.assertEqual(len(mail.outbox), 1)

        old_token = FriendInvitation.objects.get(email="guest@example.com").token

        # Resend rotates token and sends another email
        with self.captureOnCommitCallbacks(execute=True):
            resend = self.client.post(
                "/api/friends/invitations/",
                {"group": self.group.id, "email": "guest@example.com", "resend": True},
                format="json",
            )
        self.assertEqual(resend.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 2)
        new_token = FriendInvitation.objects.get(email="guest@example.com").token
        self.assertNotEqual(old_token, new_token)

    def test_group_pending_invitations_list_hides_token(self):
        self.client.post(
            "/api/friends/invitations/",
            {"group": self.group.id, "email": "pending@example.com"},
            format="json",
        )
        res = self.client.get(f"/api/friends/invitations/?group={self.group.id}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["email"], "pending@example.com")
        self.assertFalse(res.data[0]["has_account"])
        self.assertNotIn("token", res.data[0])

    def test_signup_links_pending_invitation_and_accept_links_placeholder_member(self):
        # Owner adds friend without an account
        add_res = self.client.post(
            "/api/friends/members/",
            {"group": self.group.id, "name": "Sita", "email": "sita@example.com"},
            format="json",
        )
        self.assertEqual(add_res.status_code, status.HTTP_201_CREATED)
        member_id = add_res.data["id"]

        inv = FriendInvitation.objects.get(email="sita@example.com")
        self.assertIsNone(inv.invited_user)

        # Unrelated user cannot hijack the token
        stranger = User.objects.create_user(
            username="stranger",
            email="stranger@example.com",
            password="StrongPassword123!",
            name="Stranger",
        )
        stranger_client = APIClient()
        stranger_client.force_authenticate(user=stranger)
        hijack = stranger_client.post(
            "/api/friends/invitations/accept/",
            {"token": inv.token},
            format="json",
        )
        self.assertEqual(hijack.status_code, status.HTTP_403_FORBIDDEN)

        # Invited friend now creates an account with that email
        sita = User.objects.create_user(
            username="sita",
            email="sita@example.com",
            password="StrongPassword123!",
            name="Sita Sharma",
        )
        inv.refresh_from_db()
        self.assertEqual(inv.invited_user_id, sita.id)

        sita_client = APIClient()
        sita_client.force_authenticate(user=sita)

        # Sita sees her pending invitation
        pending_res = sita_client.get("/api/friends/invitations/")
        self.assertEqual(pending_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(pending_res.data), 1)
        self.assertEqual(pending_res.data[0]["token"], inv.token)

        # Sita accepts the invitation
        accept_res = sita_client.post(
            "/api/friends/invitations/accept/",
            {"token": inv.token},
            format="json",
        )
        self.assertEqual(accept_res.status_code, status.HTTP_200_OK, accept_res.data)
        self.assertTrue(accept_res.data["success"])
        self.assertEqual(accept_res.data["member"]["id"], member_id)
        self.assertEqual(accept_res.data["member"]["member_user"], sita.id)
        self.assertTrue(accept_res.data["member"]["has_account"])
        self.assertEqual(accept_res.data["member"]["invitation_status"], "ACCEPTED")

        # Sita now sees the group
        groups_res = sita_client.get("/api/friends/groups/")
        self.assertEqual(groups_res.status_code, status.HTTP_200_OK)
        self.assertEqual([g["id"] for g in groups_res.data], [self.group.id])

    def test_unauthenticated_access_is_rejected(self):
        anon = APIClient()
        res = anon.post(
            "/api/friends/invitations/",
            {"group": self.group.id, "email": "someone@example.com"},
            format="json",
        )
        self.assertIn(res.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))


