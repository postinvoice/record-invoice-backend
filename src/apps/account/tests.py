from unittest.mock import patch
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from apps.account.models import User


class ForgotUsernameTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = "/api/account/forgot-username/"
        self.auth_url = "/api/auth/forgot-username/"

    @patch("apps.account.email.send_email_task.delay")
    def test_forgot_username_success_single_user(self, mock_email_task):
        user = User.objects.create_user(
            username="john_doe",
            name="John Doe",
            email="john@example.com",
            password="testpassword123",
        )

        response = self.client.post(self.url, {"email": "john@example.com"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("Username(s) associated with john@example.com have been sent", response.data["message"])
        self.assertTrue(mock_email_task.called)

        call_args, call_kwargs = mock_email_task.call_args
        subject = call_args[0]
        message = call_args[1]
        recipients = call_args[2]
        html_message = call_kwargs.get("html_message")

        self.assertIn("Record Invoice", subject)
        self.assertIn("john_doe", message)
        self.assertEqual(recipients, ["john@example.com"])
        self.assertIsNotNone(html_message)
        self.assertIn("john_doe", html_message)

    @patch("apps.account.email.send_email_task.delay")
    def test_forgot_username_success_multiple_users(self, mock_email_task):
        User.objects.create_user(
            username="company_admin",
            name="Company Admin",
            email="shared@example.com",
            password="testpassword123",
        )
        User.objects.create_user(
            username="company_staff",
            name="Company Staff",
            email="shared@example.com",
            password="testpassword123",
        )

        response = self.client.post(self.url, {"email": "shared@example.com"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(mock_email_task.called)

        call_args, _ = mock_email_task.call_args
        message = call_args[1]

        self.assertIn("company_admin", message)
        self.assertIn("company_staff", message)

    @patch("apps.account.email.send_email_task.delay")
    def test_forgot_username_case_insensitive(self, mock_email_task):
        User.objects.create_user(
            username="case_tester",
            name="Case Tester",
            email="case@example.com",
            password="testpassword123",
        )

        response = self.client.post(self.url, {"email": "CASE@EXAMPLE.COM"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(mock_email_task.called)
        call_args, _ = mock_email_task.call_args
        message = call_args[1]
        self.assertIn("case_tester", message)

    def test_forgot_username_missing_email(self):
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_forgot_username_invalid_email_format(self):
        response = self.client.post(self.url, {"email": "not-an-email"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    @patch("apps.account.email.send_email_task.delay")
    def test_forgot_username_non_existent_email(self, mock_email_task):
        response = self.client.post(self.url, {"email": "nonexistent@example.com"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("error", response.data)
        self.assertFalse(mock_email_task.called)

    @patch("apps.account.email.send_email_task.delay")
    def test_forgot_username_auth_prefix_url(self, mock_email_task):
        User.objects.create_user(
            username="auth_tester",
            name="Auth Tester",
            email="auth@example.com",
            password="testpassword123",
        )

        response = self.client.post(self.auth_url, {"email": "auth@example.com"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(mock_email_task.called)
