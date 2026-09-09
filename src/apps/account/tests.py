from unittest.mock import patch
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from apps.account.models import User, Organization, OrganizationMember, OrganizationInvite


class ForgotUsernameTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = "/api/account/forgot-username/"
        self.auth_url = "/api/auth/forgot-username/"

    @patch("apps.account.views.send_forgot_username_email")
    def test_forgot_username_success_single_user(self, mock_send_email):
        user = User.objects.create_user(
            username="john_doe",
            name="John Doe",
            email="john@example.com",
            password="testpassword123",
        )

        response = self.client.post(self.url, {"email": "john@example.com"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("Username(s) associated with john@example.com have been sent", response.data["message"])
        self.assertTrue(mock_send_email.called)
        mock_send_email.assert_called_with("john@example.com")

    @patch("apps.account.views.send_forgot_username_email")
    def test_forgot_username_case_insensitive(self, mock_send_email):
        User.objects.create_user(
            username="case_tester",
            name="Case Tester",
            email="case@example.com",
            password="testpassword123",
        )

        response = self.client.post(self.url, {"email": "CASE@EXAMPLE.COM"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(mock_send_email.called)

    def test_forgot_username_missing_email(self):
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_forgot_username_invalid_email_format(self):
        response = self.client.post(self.url, {"email": "not-an-email"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    @patch("apps.account.views.send_forgot_username_email")
    def test_forgot_username_non_existent_email(self, mock_send_email):
        mock_send_email.side_effect = Exception("User with this email does not exist.")
        response = self.client.post(self.url, {"email": "nonexistent@example.com"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)

    @patch("apps.account.views.send_forgot_username_email")
    def test_forgot_username_auth_prefix_url(self, mock_send_email):
        User.objects.create_user(
            username="auth_tester",
            name="Auth Tester",
            email="auth@example.com",
            password="testpassword123",
        )

        response = self.client.post(self.auth_url, {"email": "auth@example.com"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(mock_send_email.called)


class OrganizationInvitationAndMemberTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.owner = User.objects.create_user(
            username="org_owner",
            name="Org Owner",
            email="owner@org.com",
            password="password123",
        )
        self.org1 = Organization.objects.create(name="Acme Corp", user=self.owner, is_default=True)
        self.owner.active_organization = self.org1
        self.owner.save()
        OrganizationMember.objects.create(organization=self.org1, user=self.owner, role="OWNER")

        self.member_user = User.objects.create_user(
            username="org_member",
            name="Org Member",
            email="member@org.com",
            password="password123",
        )
        self.org2 = Organization.objects.create(name="Beta LLC", user=self.member_user, is_default=True)
        self.member_user.active_organization = self.org2
        self.member_user.save()
        OrganizationMember.objects.create(organization=self.org2, user=self.member_user, role="OWNER")

        self.client.force_authenticate(user=self.owner)

    @patch("apps.account.views.send_organization_invitation_email")
    def test_create_invite(self, mock_email):
        mock_email.return_value = (True, None)
        url = f"/api/account/{self.org1.id}/invite/"
        payload = {"email": "invitee@example.com", "role": "EDITOR"}

        response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["email"], "invitee@example.com")
        self.assertTrue(OrganizationInvite.objects.filter(email="invitee@example.com", organization=self.org1).exists())
        self.assertTrue(mock_email.called)

    def test_accept_invite_and_switch_org(self):
        from django.utils import timezone
        from datetime import timedelta
        invite = OrganizationInvite.objects.create(
            organization=self.org1,
            email=self.member_user.email,
            role="EDITOR",
            invited_by=self.owner,
            expires_at=timezone.now() + timedelta(days=7),
            token="testtoken123",
        )

        self.client.force_authenticate(user=self.member_user)
        response = self.client.post("/api/account/accept-invite/", {"token": invite.token}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.member_user.refresh_from_db()
        self.assertEqual(self.member_user.active_organization, self.org1)
        self.assertTrue(OrganizationMember.objects.filter(organization=self.org1, user=self.member_user, role="EDITOR").exists())

        self.assertIn("members", response.data)
        members = response.data["members"]
        self.assertEqual(len(members), 2)
        roles = {m["username"]: m["role"] for m in members}
        self.assertEqual(roles["org_owner"], "OWNER")
        self.assertEqual(roles["org_member"], "EDITOR")

    def test_list_organization_members(self):
        OrganizationMember.objects.create(organization=self.org1, user=self.member_user, role="VIEWER")
        response = self.client.get(f"/api/account/{self.org1.id}/members/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)
        current_user_flags = [m["is_current_user"] for m in response.data if m["username"] == "org_owner"]
        self.assertTrue(current_user_flags[0])

    def test_switch_organization_instant(self):
        OrganizationMember.objects.create(organization=self.org2, user=self.owner, role="EDITOR")

        response = self.client.post("/api/account/switch/", {"organization_id": self.org2.id}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.active_organization, self.org2)
        self.assertIn("members", response.data)
        self.assertIn("organization", response.data)

    def test_update_member_role_and_remove(self):
        member_record = OrganizationMember.objects.create(organization=self.org1, user=self.member_user, role="EDITOR")

        patch_url = f"/api/account/{self.org1.id}/members/{member_record.id}/"
        response = self.client.patch(patch_url, {"role": "VIEWER"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        member_record.refresh_from_db()
        self.assertEqual(member_record.role, "VIEWER")

        delete_response = self.client.delete(patch_url)
        self.assertEqual(delete_response.status_code, status.HTTP_200_OK)
        self.assertFalse(OrganizationMember.objects.filter(id=member_record.id).exists())

