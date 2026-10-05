from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase
from rest_framework import status
from apps.family.models import (
    Family,
    FamilyMember,
    FamilyExpense,
    FamilyIncome,
    FamilyCategory,
    FamilyInvestment,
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
        )

        # Head creates family member record for self
        self.member_head = FamilyMember.objects.create(
            family=self.family,
            user=self.user_a,
            member_user=self.user_a,
            name="User A",
            relation="HEAD",
            email=self.user_a.email,
        )

        # Family member record for User B
        self.member_b = FamilyMember.objects.create(
            family=self.family,
            user=self.user_b,
            member_user=self.user_b,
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
        )

    def test_added_family_member_can_see_family_expenses(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/expenses/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        exp_ids = [e["id"] for e in response.data]
        self.assertIn(self.family_expense.id, exp_ids)

    def test_added_family_member_cannot_see_other_user_incomes(self):
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/incomes/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        inc_ids = [i["id"] for i in response.data]
        self.assertNotIn(self.family_income.id, inc_ids)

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

    def test_family_member_is_self_flag(self):
        # When User A calls /members/, member_head is_self=True, member_b is_self=False
        self.client.force_authenticate(user=self.user_a)
        response_a = self.client.get("/api/family/members/")
        self.assertEqual(response_a.status_code, status.HTTP_200_OK)
        members_a = {m["id"]: m for m in response_a.data}
        self.assertTrue(members_a[self.member_head.id]["is_self"])
        self.assertFalse(members_a[self.member_b.id]["is_self"])

        # When User B calls /members/, member_b is_self=True, member_head is_self=False
        self.client.force_authenticate(user=self.user_b)
        response_b = self.client.get("/api/family/members/")
        self.assertEqual(response_b.status_code, status.HTTP_200_OK)
        members_b = {m["id"]: m for m in response_b.data}
        self.assertTrue(members_b[self.member_b.id]["is_self"])
        self.assertFalse(members_b[self.member_head.id]["is_self"])

    def test_user_b_cannot_see_user_a_personal_expense_in_default_list(self):
        # When User B queries all expenses without scope param, User B gets shared + B's personal
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/expenses/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        exp_ids = [e["id"] for e in response.data]

        self.assertIn(self.family_expense.id, exp_ids)
        self.assertIn(self.personal_expense_b.id, exp_ids)
        self.assertNotIn(self.personal_expense_a.id, exp_ids)

    def test_user_b_cannot_access_or_modify_user_a_personal_expense(self):
        self.client.force_authenticate(user=self.user_b)

        # GET detail of User A's personal expense returns 404
        get_res = self.client.get(f"/api/family/expenses/{self.personal_expense_a.id}/")
        self.assertEqual(get_res.status_code, status.HTTP_404_NOT_FOUND)

        # PATCH User A's personal expense returns 404
        patch_res = self.client.patch(
            f"/api/family/expenses/{self.personal_expense_a.id}/",
            {"name": "Hacked Expense"},
        )
        self.assertEqual(patch_res.status_code, status.HTTP_404_NOT_FOUND)

        # DELETE User A's personal expense returns 404
        del_res = self.client.delete(f"/api/family/expenses/{self.personal_expense_a.id}/")
        self.assertEqual(del_res.status_code, status.HTTP_404_NOT_FOUND)

    def test_create_personal_expense_auto_assigns_to_self(self):
        self.client.force_authenticate(user=self.user_b)
        payload = {
            "family": self.family.id,
            "name": "User B Coffee",
            "amount": 150.00,
            "expense_date": "2026-09-22",
            "scope": "PERSONAL",
        }
        res = self.client.post("/api/family/expenses/", payload)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        created_id = res.data["id"]

        # Verify User A cannot see this new personal expense
        self.client.force_authenticate(user=self.user_a)
        res_a = self.client.get("/api/family/expenses/")
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        exp_ids_a = [e["id"] for e in res_a.data]
        self.assertNotIn(created_id, exp_ids_a)

    def test_sell_investment_creates_income_entry(self):
        inv = FamilyInvestment.objects.create(
            user=self.user_a,
            member=self.member_head,
            name="Tech Stock",
            investment_type="STOCKS",
            invested_amount=50000.00,
            current_value=65000.00,
            start_date="2025-01-01",
        )
        self.client.force_authenticate(user=self.user_a)
        sell_payload = {
            "sale_amount": 70000.00,
            "sale_date": "2026-10-04",
            "record_as_income": True,
            "notes": "Redeemed with profit",
        }
        res = self.client.post(f"/api/family/investments/{inv.id}/sell/", sell_payload)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "SOLD")
        self.assertEqual(float(res.data["sale_amount"]), 70000.00)

        # Verify income entry was automatically created
        income_res = self.client.get("/api/family/incomes/")
        self.assertEqual(income_res.status_code, status.HTTP_200_OK)
        inc_names = [i["name"] for i in income_res.data]
        self.assertIn("Investment Sale: Tech Stock", inc_names)

    def test_user_b_cannot_see_user_a_investment(self):
        inv = FamilyInvestment.objects.create(
            user=self.user_a,
            member=self.member_head,
            name="User A Bond",
            investment_type="BONDS",
            invested_amount=10000.00,
            is_private=False,
        )
        self.client.force_authenticate(user=self.user_b)
        response = self.client.get("/api/family/investments/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        inv_ids = [item["id"] for item in response.data]
        self.assertNotIn(inv.id, inv_ids)



