from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status

from apps.account.models import Organization, OrganizationMember
from apps.expense.models import Category, Expense

User = get_user_model()


class ExpenseViewTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="testuser",
            email="test@example.com",
            password="password123",
            name="Test User",
        )
        self.client.force_authenticate(user=self.user)
        self.category = Category.objects.create(
            name="Food", description="Food & Dining", category_type="General"
        )
        self.org = Organization.objects.create(name="Test Org", owner=self.user)
        OrganizationMember.objects.create(
            organization=self.org, user=self.user, role="OWNER"
        )

    def test_post_single_item_with_items_key(self):
        payload = {
            "date": "2026-09-14",
            "title": "Office Lunch",
            "remarks": "Team lunch",
            "shipping_charge": 5,
            "items": [
                {
                    "name": "Pizza",
                    "price": 25.0,
                    "category": self.category.id,
                }
            ],
        }
        response = self.client.post(
            "/api/expense/expense/",
            payload,
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.org.id),
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Expense.objects.count(), 1)
        exp = Expense.objects.first()
        self.assertEqual(exp.name, "Pizza")
        self.assertEqual(exp.price, 25.0)
        self.assertEqual(exp.organization, self.org)

    def test_post_list_payload_downloaded_from_org(self):
        # Simulating downloaded expense JSON list uploaded to family/personal (no org header)
        payload = [
            {
                "name": "Grocery Item 1",
                "price": 15.5,
                "date": "2026-09-14T10:00:00Z",
                "category_name": "Food",
                "title": "Supermarket",
                "remarks": "Personal buy",
            },
            {
                "name": "Grocery Item 2",
                "price": 40.0,
                "date": "2026-09-14T11:00:00Z",
                "category": self.category.id,
                "title": "Supermarket",
            },
        ]
        response = self.client.post(
            "/api/expense/expense/",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Expense.objects.count(), 2)
        expenses = Expense.objects.filter(user=self.user, organization__isnull=True)
        self.assertEqual(expenses.count(), 2)

    def test_post_single_expense_dict_directly(self):
        payload = {
            "name": "Taxi",
            "price": 12.0,
            "date": "2026-09-14",
            "category_name": "Travel",
            "title": "Airport Ride",
        }
        response = self.client.post(
            "/api/expense/expense/",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        exp = Expense.objects.get(name="Taxi")
        self.assertEqual(exp.price, 12.0)
        self.assertEqual(exp.category.name, "Travel")

