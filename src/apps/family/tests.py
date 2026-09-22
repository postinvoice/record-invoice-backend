import os
import django
from django.apps import apps

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
if not apps.ready:
    django.setup()

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status
from apps.family.models import FamilyMember, FamilyTransaction

User = get_user_model()


class FamilySharedExpensesTests(APITestCase):
    def setUp(self):
        # Create head of family user (User A)
        self.user_a = User.objects.create_user(
            username="usera",
            email="usera@example.com",
            password="password123",
            first_name="User",
            last_name="A",
        )

        # Create added family member user (User B)
        self.user_b = User.objects.create_user(
            username="userb",
            email="userb@example.com",
            password="password123",
            first_name="User",
            last_name="B",
        )

        # Head creates family member record for self
        self.member_head = FamilyMember.objects.create(
            user=self.user_a,
            created_by=self.user_a,
            name="User A",
            relation="HEAD",
            email=self.user_a.email,
        )

        # Head creates family member record for User B
        self.member_b = FamilyMember.objects.create(
            user=self.user_a,
            created_by=self.user_a,
            name="User B",
            relation="SPOUSE",
            email=self.user_b.email,
        )

        # User A creates a SHARED expense for the family
        self.shared_expense = FamilyTransaction.objects.create(
            user=self.user_a,
            created_by=self.user_a,
            transaction_type="EXPENSE",
            category="Groceries",
            amount=1500.00,
            transaction_date="2026-09-20",
            scope="SHARED",
            is_private=False,
            notes="Family grocery shopping",
        )

        # User A creates a PERSONAL private expense
        self.personal_expense = FamilyTransaction.objects.create(
            user=self.user_a,
            created_by=self.user_a,
            transaction_type="EXPENSE",
            category="Personal Care",
            amount=500.00,
            transaction_date="2026-09-21",
            scope="PERSONAL",
            is_private=True,
            notes="Private haircut",
        )

    def test_added_family_member_can_see_shared_expenses(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/transactions/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        txs = response.data
        tx_ids = [tx["id"] for tx in txs]

        # User B MUST see the shared expense
        self.assertIn(self.shared_expense.id, tx_ids)
        # User B MUST NOT see User A's private personal expense
        self.assertNotIn(self.personal_expense.id, tx_ids)

    def test_added_family_member_summary_includes_shared_expenses(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/summary/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data

        self.assertEqual(float(data["shared_expense_total"]), 1500.00)
        self.assertGreaterEqual(data["member_count"], 2)

    def test_added_family_member_can_view_family_members(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/members/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        members = response.data
        member_emails = [m.get("email") for m in members]

        self.assertIn(self.user_b.email, member_emails)
        self.assertIn(self.user_a.email, member_emails)
