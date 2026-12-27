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


class OrganizationSwitchDataVisibilityTests(TestCase):
    def setUp(self):
        from apps.organization.sales.models import Client, Product, Invoice
        from apps.organization.expense.models import Category, Expense
        from django.utils import timezone

        self.client = APIClient()

        # Create Owner and Org
        self.owner = User.objects.create_user(
            username="owner_user",
            name="Owner User",
            email="owner@testcorp.com",
            password="password123",
        )
        self.org = Organization.objects.create(
            name="Shared Org",
            organization_name="Shared Org",
            user=self.owner,
            is_default=True,
        )
        self.owner.active_organization = self.org
        self.owner.save()
        OrganizationMember.objects.create(organization=self.org, user=self.owner, role="OWNER")

        # Create Invited Member
        self.member = User.objects.create_user(
            username="invited_member",
            name="Invited Member",
            email="invited@testcorp.com",
            password="password123",
        )
        # Invited member starts with their own personal org
        self.member_org = Organization.objects.create(
            name="Member Personal",
            organization_name="Member Personal",
            user=self.member,
            is_default=True,
        )
        self.member.active_organization = self.member_org
        self.member.save()
        OrganizationMember.objects.create(organization=self.member_org, user=self.member, role="OWNER")

        # Create Client, Product, Invoice, Expense belonging to Shared Org
        self.shared_client = Client.objects.create(
            client_name="Client Alpha",
            address_line_1="Kathmandu",
            organization=self.org,
            user=self.owner,
        )
        self.shared_product = Product.objects.create(
            name="Product Beta",
            rate=150.0,
            status=True,
            organization=self.org,
            user=self.owner,
        )
        self.shared_invoice = Invoice.objects.create(
            client=self.shared_client,
            total_amount=1500.0,
            due_amount=500.0,
            invoice_status="PARTIALLY_PAID",
            payment_terms="30 Days",
            organization=self.org,
            user=self.owner,
            date=timezone.now(),
        )
        self.expense_category = Category.objects.create(
            name="Office Supplies",
            description="Office stationery and supplies",
            category_type="Business",
        )
        self.shared_expense = Expense.objects.create(
            organization=self.org,
            user=self.owner,
            name="Printer Ink",
            price=200.0,
            total_amount=200.0,
            category=self.expense_category,
            date=timezone.now(),
        )

    def test_invited_user_switches_and_sees_all_org_data_with_no_portfolio_word(self):
        import json

        # Add member to shared org as EDITOR
        OrganizationMember.objects.create(
            organization=self.org,
            user=self.member,
            role="EDITOR",
        )

        # Member logs in
        self.client.force_authenticate(user=self.member)

        # 1. Switch to Shared Org
        switch_res = self.client.post("/api/account/switch/", {"organization_id": self.org.id}, format="json")
        self.assertEqual(switch_res.status_code, status.HTTP_200_OK)
        self.member.refresh_from_db()
        self.assertEqual(self.member.active_organization, self.org)

        # Check payload does not contain "portfolio"
        switch_json = json.dumps(switch_res.data, default=str)
        self.assertNotIn("portfolio", switch_json.lower())

        # 2. Check my-organizations
        my_orgs_res = self.client.get("/api/account/my-organizations/")
        self.assertEqual(my_orgs_res.status_code, status.HTTP_200_OK)
        org_items = my_orgs_res.data if isinstance(my_orgs_res.data, list) else my_orgs_res.data.get("results", [])
        shared_org_item = next((o for o in org_items if o["id"] == self.org.id), None)
        self.assertIsNotNone(shared_org_item)
        self.assertTrue(shared_org_item["is_active"])
        self.assertNotIn("portfolio", json.dumps(my_orgs_res.data, default=str).lower())

        # 3. Check Clients API
        clients_res = self.client.get("/api/sales/clients/")
        self.assertEqual(clients_res.status_code, status.HTTP_200_OK)
        client_names = [c["client_name"] for c in (clients_res.data if isinstance(clients_res.data, list) else clients_res.data.get("results", []))]
        self.assertIn("Client Alpha", client_names)
        self.assertNotIn("portfolio", json.dumps(clients_res.data, default=str).lower())

        # 4. Check Products API
        products_res = self.client.get("/api/sales/products/")
        self.assertEqual(products_res.status_code, status.HTTP_200_OK)
        product_names = [p["name"] for p in (products_res.data if isinstance(products_res.data, list) else products_res.data.get("results", []))]
        self.assertIn("Product Beta", product_names)
        self.assertNotIn("portfolio", json.dumps(products_res.data, default=str).lower())

        # 5. Check Invoices API
        invoices_res = self.client.get("/api/sales/invoice/")
        self.assertEqual(invoices_res.status_code, status.HTTP_200_OK)
        if isinstance(invoices_res.data, list):
            invoice_items = invoices_res.data
        elif "data" in invoices_res.data:
            invoice_items = invoices_res.data["data"]
        else:
            invoice_items = invoices_res.data.get("results", [])
        self.assertTrue(len(invoice_items) >= 1)
        self.assertEqual(invoice_items[0]["id"], self.shared_invoice.id)
        self.assertNotIn("portfolio", json.dumps(invoices_res.data, default=str).lower())

        # 6. Check Sales Count API
        sales_count_res = self.client.get("/api/sales/counts/")
        self.assertEqual(sales_count_res.status_code, status.HTTP_200_OK)
        self.assertTrue(isinstance(sales_count_res.data, list))
        self.assertTrue(any(row.get("sales") == 1500.0 and row.get("expenses") == 200.0 for row in sales_count_res.data))
        self.assertNotIn("portfolio", json.dumps(sales_count_res.data, default=str).lower())

        # 7. Check Expenses API
        expense_res = self.client.get("/api/expense/expense/")
        self.assertEqual(expense_res.status_code, status.HTTP_200_OK)
        expense_items = expense_res.data if isinstance(expense_res.data, list) else expense_res.data.get("results", [])
        self.assertTrue(len(expense_items) >= 1)
        self.assertEqual(expense_items[0]["name"], "Printer Ink")
        self.assertNotIn("portfolio", json.dumps(expense_res.data, default=str).lower())


class UserRegistrationAndAuthTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    @patch("apps.account.email.send_otp")
    def test_manual_registration_with_email_and_password(self, mock_send_otp):
        mock_send_otp.return_value = (True, None)

        payload = {
            "email": "newuser@gmail.com",
            "password": "strongPassword123!",
            "password2": "strongPassword123!",
        }

        response = self.client.post("/api/account/register/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data.get("otp_required"))
        self.assertEqual(response.data.get("email"), "newuser@gmail.com")
        from django.conf import settings
        if settings.DEBUG:
            self.assertIn("otp", response.data)

        # Check user created
        user = User.objects.filter(email="newuser@gmail.com").first()
        self.assertIsNotNone(user)
        self.assertFalse(user.is_varified)
        self.assertTrue(user.username.startswith("newuser"))

        # Check default organization created
        self.assertIsNotNone(user.active_organization)

    def test_login_with_email_and_username(self):
        user = User.objects.create_user(
            username="testloginuser",
            email="testlogin@gmail.com",
            password="mySecurePassword123",
            name="Test Login",
        )

        # 1. Login with username
        res1 = self.client.post("/api/account/login/", {
            "username": "testloginuser",
            "password": "mySecurePassword123",
        }, format="json")
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertIn("token", res1.data)

        # 2. Login with email
        res2 = self.client.post("/api/account/login/", {
            "username": "testlogin@gmail.com",
            "password": "mySecurePassword123",
        }, format="json")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertIn("token", res2.data)

    def test_verify_otp_activates_user(self):
        from apps.account.models import OTP
        user = User.objects.create_user(
            username="otpuser",
            email="otpuser@gmail.com",
            password="mySecurePassword123",
            name="OTP User",
        )
        user.is_varified = False
        user.save()

        OTP.objects.create(user=user, otp=1234)

        res = self.client.post("/api/account/verify-otp/", {
            "email": "otpuser@gmail.com",
            "otp": "1234",
        }, format="json")

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.is_varified)

    @patch("apps.account.email.send_otp")
    def test_set_credentials_with_otp(self, mock_send_otp):
        mock_send_otp.return_value = (True, None)
        from apps.account.models import OTP

        user = User.objects.create_user(
            username="oauth_user_123",
            email="oauthuser@gmail.com",
            name="OAuth User",
        )
        self.client.force_authenticate(user=user)

        # Step 1: Request OTP
        req_otp_res = self.client.post("/api/account/set-credentials/", {"request_otp": True}, format="json")
        self.assertEqual(req_otp_res.status_code, status.HTTP_200_OK)
        self.assertTrue(req_otp_res.data.get("otp_sent"))

        # Create OTP in DB
        OTP.objects.create(user=user, otp=5678)

        # Step 2: Set new username and password
        set_res = self.client.post("/api/account/set-credentials/", {
            "otp": "5678",
            "username": "custom_chosen_username",
            "password": "NewStrongPassword123",
            "confirm_password": "NewStrongPassword123",
        }, format="json")

        self.assertEqual(set_res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.username, "custom_chosen_username")
        self.assertTrue(user.check_password("NewStrongPassword123"))

    def test_google_login_updates_first_and_last_name(self):
        # 1. New Google user registration with first and last name
        res = self.client.post("/api/account/google/callback/", {
            "email": "googleuser@gmail.com",
            "name": "Bipin Gaire",
            "given_name": "Bipin",
            "family_name": "Gaire",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["user"]["first_name"], "Bipin")
        self.assertEqual(res.data["user"]["last_name"], "Gaire")

        user = User.objects.get(email="googleuser@gmail.com")
        self.assertEqual(user.first_name, "Bipin")
        self.assertEqual(user.last_name, "Gaire")

        # 2. Existing user login updating first and last name
        res2 = self.client.post("/api/account/google/callback/", {
            "email": "googleuser@gmail.com",
            "name": "Bipin Sharma",
            "given_name": "Bipin",
            "family_name": "Sharma",
        }, format="json")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.last_name, "Sharma")
        self.assertEqual(user.name, "Bipin Sharma")

    def test_organization_default_invoice_template_and_logo_rbac(self):
        from apps.account.models import Organization, OrganizationMember

        owner = User.objects.create_user(
            username="tpl_owner",
            email="tpl_owner@example.com",
            password="Password123!",
            name="Owner User",
        )
        editor = User.objects.create_user(
            username="tpl_editor",
            email="tpl_editor@example.com",
            password="Password123!",
            name="Editor User",
        )
        viewer = User.objects.create_user(
            username="tpl_viewer",
            email="tpl_viewer@example.com",
            password="Password123!",
            name="Viewer User",
        )

        org = Organization.objects.create(
            user=owner,
            created_by=owner,
            name="Himalayan Traders",
            organization_name="Himalayan Traders Pvt. Ltd.",
        )
        OrganizationMember.objects.create(organization=org, user=owner, role="OWNER")
        OrganizationMember.objects.create(organization=org, user=editor, role="EDITOR")
        OrganizationMember.objects.create(organization=org, user=viewer, role="VIEWER")

        owner.active_organization = org
        owner.save(update_fields=["active_organization"])
        editor.active_organization = org
        editor.save(update_fields=["active_organization"])
        viewer.active_organization = org
        viewer.save(update_fields=["active_organization"])

        # 1. Owner saves valid default template + valid 1x1 PNG logo + PAN/VAT
        tiny_png = (
            "data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        self.client.force_authenticate(user=owner)
        res = self.client.patch(
            "/api/organizations/invoice-template/",
            {
                "invoice_template": "emerald_ledger",
                "logo": tiny_png,
                "pan_number": "601234567",
                "vat_number": "601234567",
                "address": "Kathmandu, Nepal",
                "phone": "01-4400000",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["invoice_template"], "emerald_ledger")
        org.refresh_from_db()
        self.assertEqual(org.invoice_template, "emerald_ledger")
        self.assertEqual(org.pan_number, "601234567")
        self.assertTrue(org.logo.startswith("data:image/png;base64,"))

        # 2. Invalid template ID is rejected
        bad_tpl = self.client.patch(
            "/api/organizations/invoice-template/",
            {"invoice_template": "nonexistent_template"},
            format="json",
        )
        self.assertEqual(bad_tpl.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. SVG payload is rejected to prevent stored XSS
        svg_res = self.client.patch(
            "/api/organizations/invoice-template/",
            {"logo": "data:image/svg+xml;base64,PHN2Zz48c2NyaXB0PmFsZXJ0KDEpPC9zY3JpcHQ+PC9zdmc+"},
            format="json",
        )
        self.assertEqual(svg_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Editor can update template, but cannot change company PAN/logo
        self.client.force_authenticate(user=editor)
        ed_ok = self.client.patch(
            "/api/organizations/invoice-template/",
            {"invoice_template": "royal_indigo"},
            format="json",
        )
        self.assertEqual(ed_ok.status_code, status.HTTP_200_OK)
        ed_forbidden = self.client.patch(
            "/api/organizations/invoice-template/",
            {"invoice_template": "warm_amber", "pan_number": "999999999"},
            format="json",
        )
        self.assertEqual(ed_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # 5. Viewer is forbidden from changing company default template
        self.client.force_authenticate(user=viewer)
        vw_forbidden = self.client.patch(
            "/api/organizations/invoice-template/",
            {"invoice_template": "minimal_mono"},
            format="json",
        )
        self.assertEqual(vw_forbidden.status_code, status.HTTP_403_FORBIDDEN)

    def test_ai_bill_scanner_matching_and_validation(self):
        from apps.account.ai_bill_scanner import (
            AiScannerValidationError,
            decode_and_validate_scan_image,
            normalize_scanned_date,
            postprocess_expense_scan,
            postprocess_invoice_scan,
        )

        # Reject SVG XSS payloads and spoofed PNG magic bytes
        with self.assertRaises(AiScannerValidationError):
            decode_and_validate_scan_image(
                image_data_url="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="
            )
        with self.assertRaises(AiScannerValidationError):
            decode_and_validate_scan_image(
                image_data_url="data:image/png;base64,bm90YXBuZw=="
            )

        # Nepal BS -> AD conversion
        self.assertEqual(normalize_scanned_date("2083-01-01"), "2026-04-14")

        # Invoice matching enforces active org registered products & clients (blocks IDOR)
        products = [
            {"id": 10, "name": "Basmati Rice 25kg", "brand": "Thakali", "size": "25kg", "rate": 2500.0},
            {"id": 11, "name": "Mustard Oil 1L", "brand": "Dhara", "size": "1L", "rate": 320.0},
        ]
        clients = [{"id": 5, "client_name": "Everest Mart Pvt Ltd", "pan_number": "601234567"}]
        inv = postprocess_invoice_scan(
            {
                "bill_number": "INV-042",
                "date": "2083-01-01",
                "client_id": 999,
                "client_name_raw": "Everest Mart",
                "payment_status": "PAID",
                "items": [
                    {"product_id": 10, "raw_name": "Basmati Rice", "quantity": 2, "rate": 2450},
                    {"product_id": 999, "raw_name": "Dhara Mustard Oil 1L", "quantity": 5, "rate": 0},
                ],
            },
            products,
            clients,
        )
        self.assertEqual(inv["bill_number"], 42)
        self.assertEqual(inv["client_id"], 5)
        self.assertEqual([i["product_id"] for i in inv["items"]], [10, 11])
        self.assertEqual(inv["items"][1]["rate"], 320.0)

        # Expenses choose defined category or default to Others without suggesting registration
        cats = [{"id": 1, "name": "Food & Dining"}, {"id": 2, "name": "Fuel"}, {"id": 3, "name": "Others"}]
        matched_exp = postprocess_expense_scan(
            "business_expense",
            {"title": "Petrol Pump", "amount": 1500, "date": "2026-04-14", "category_name": "Fuel"},
            cats,
        )
        self.assertEqual(matched_exp["category_id"], 2)
        self.assertEqual(matched_exp["category_name"], "Fuel")

        fallback_exp = postprocess_expense_scan(
            "family_expense",
            {"title": "Misc Hardware", "amount": 600, "date": "2026-04-14", "category_name": "Unknown XYZ"},
            cats,
        )
        self.assertEqual(fallback_exp["category_id"], 3)
        self.assertEqual(fallback_exp["category_name"], "Others")
