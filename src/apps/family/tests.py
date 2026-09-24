from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status
from apps.family.models import (
    Family,
    FamilyMember,
    FamilyExpense,
    FamilyIncome,
    FamilyCategory,
)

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

        # Create Family
        self.family = Family.objects.create(
            name="A Family",
            created_by=self.user_a,
        )

        # Head creates family member record for self
        self.member_head = FamilyMember.objects.create(
            family=self.family,
            user=self.user_a,
            created_by=self.user_a,
            name="User A",
            relation="HEAD",
            email=self.user_a.email,
        )

        # Head creates family member record for User B (added to family)
        self.member_b = FamilyMember.objects.create(
            family=self.family,
            user=self.user_a,
            created_by=self.user_a,
            name="User B",
            relation="SPOUSE",
            email=self.user_b.email,
        )

        # Categories
        self.cat_groceries = FamilyCategory.objects.create(
            name="Groceries", type="EXPENSE", user=self.user_a
        )
        self.cat_salary = FamilyCategory.objects.create(
            name="Salary", type="INCOME", user=self.user_a
        )

        # FamilyExpense (shared)
        self.family_expense = FamilyExpense.objects.create(
            family=self.family,
            category=self.cat_groceries,
            name="Weekly Groceries",
            amount=2000.00,
            expense_date="2026-09-20",
            paid_by=self.member_head,
            created_by=self.user_a,
        )

        # FamilyIncome (shared)
        self.family_income = FamilyIncome.objects.create(
            family=self.family,
            category=self.cat_salary,
            name="Joint Business",
            amount=5000.00,
            income_date="2026-09-20",
            user=self.user_a,
            email=self.user_a.email,
            created_by=self.user_a,
        )

        # User A creates a personal expense
        self.personal_expense_a = FamilyExpense.objects.create(
            family=self.family,
            category=self.cat_groceries,
            name="User A haircut",
            amount=500.00,
            expense_date="2026-09-21",
            scope="PERSONAL",
            paid_by=self.member_head,
            created_by=self.user_a,
        )

        # User B creates a personal expense
        self.personal_expense_b = FamilyExpense.objects.create(
            family=self.family,
            category=self.cat_groceries,
            name="User B shoes",
            amount=300.00,
            expense_date="2026-09-21",
            scope="PERSONAL",
            paid_by=self.member_b,
            created_by=self.user_b,
        )

    def test_added_family_member_can_see_family_expenses(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/expenses/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        exp_ids = [e["id"] for e in response.data]
        self.assertIn(self.family_expense.id, exp_ids)

    def test_added_family_member_can_see_family_incomes(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/incomes/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        inc_ids = [i["id"] for i in response.data]
        self.assertIn(self.family_income.id, inc_ids)

    def test_personal_scope_shows_only_loggedin_user_personal_data(self):
        # User B requesting personal transactions
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/transactions/?scope=PERSONAL")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        tx_ids = [tx["id"] for tx in response.data]

        # User B must see ONLY User B's personal expense
        self.assertIn(self.personal_expense_b.id, tx_ids)
        # User B must NOT see User A's personal expense
        self.assertNotIn(self.personal_expense_a.id, tx_ids)

    def test_shared_scope_shows_family_shared_data(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/transactions/?scope=SHARED")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        tx_ids = [tx["id"] for tx in response.data]

        self.assertIn(self.family_expense.id, tx_ids)
        self.assertNotIn(self.personal_expense_a.id, tx_ids)
        self.assertNotIn(self.personal_expense_b.id, tx_ids)

    def test_user_can_create_multiple_families(self):
        self.client.force_authenticate(user=self.user_a)
        response = self.client.post("/api/family/families/", {"name": "Another Family"})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "Another Family")

    def test_create_income_saves_user_email_and_family_id(self):
        self.client.force_authenticate(user=self.user_b)
        payload = {
            "family": self.family.id,
            "name": "Freelance Project",
            "amount": 1500.00,
            "income_date": "2026-09-22",
            "scope": "SHARED",
        }
        response = self.client.post("/api/family/incomes/", payload)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["family"], self.family.id)
        self.assertEqual(response.data["user"], self.user_b.id)
        self.assertEqual(response.data["email"], self.user_b.email)

    def test_summary_personal_scope_isolates_personal_data(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/summary/?scope=personal")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data
        # Only User B's personal expense of 300.00
        self.assertEqual(float(data["expense_total"]), 300.00)
        self.assertEqual(float(data["personal_expense_total"]), 300.00)
        self.assertEqual(float(data["shared_expense_total"]), 0.00)

    def test_added_family_member_can_view_family_members(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/members/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        members = response.data
        member_emails = [m.get("email") for m in members]

        self.assertIn(self.user_b.email, member_emails)
        self.assertIn(self.user_a.email, member_emails)

    def test_head_user_a_cannot_see_user_b_personal_data(self):
        # User A requesting personal transactions / expenses
        self.client.force_authenticate(user=self.user_a)
        response = self.client.get("/api/family/transactions/?scope=PERSONAL")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        tx_ids = [tx["id"] for tx in response.data]

        # User A must see ONLY User A's personal expense
        self.assertIn(self.personal_expense_a.id, tx_ids)
        # User A must NOT see User B's personal expense
        self.assertNotIn(self.personal_expense_b.id, tx_ids)

        # User A requesting personal expenses endpoint
        response_exp = self.client.get("/api/family/expenses/?scope=PERSONAL")
        self.assertEqual(response_exp.status_code, status.HTTP_200_OK)
        exp_ids = [e["id"] for e in response_exp.data]
        self.assertIn(self.personal_expense_a.id, exp_ids)
        self.assertNotIn(self.personal_expense_b.id, exp_ids)

    def test_combined_scope_shows_only_expenses_and_no_income(self):
        self.client.force_authenticate(user=self.user_a)
        response = self.client.get("/api/family/summary/?scope=combined")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data
        # Income fields must NOT be exposed in combined view
        self.assertNotIn("income_total", data)
        self.assertNotIn("monthly_income", data)
        self.assertNotIn("income_by_category", data)
        self.assertEqual(data["recent_family_incomes"], [])
        # Only expenses are shown
        self.assertEqual(float(data["expense_total"]), 2500.00)  # 2000 shared + 500 personal
        self.assertEqual(float(data["shared_expense_total"]), 2000.00)
        self.assertEqual(float(data["personal_expense_total"]), 500.00)



