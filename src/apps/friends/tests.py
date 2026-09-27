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

