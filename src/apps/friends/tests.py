from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from django.contrib.auth import get_user_model
from apps.account.models import Organization, OrganizationMember
from apps.friends.models import FriendGroup, FriendExpense

User = get_user_model()


class FriendExpenseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", email="test@example.com", password="password123")
        self.org = Organization.objects.create(name="Test Org", account_type="FRIEND", user=self.user, created_by=self.user)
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
        self.assertEqual(len(response.data), 2)
