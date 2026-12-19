from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.account.models import (
    User,
    Organization,
    OrganizationMember,
    OrganizationInvite,
    OTP,
    get_organization_associated_emails,
)
from apps.account.email import send_otp


class OrganizationSwitchOTPTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Create primary owner user
        self.owner = User.objects.create_user(
            username="owner_user",
            email="owner@example.com",
            password="testpassword123",
            name="Owner User",
            is_varified=True,
        )

        # Create creator user
        self.creator = User.objects.create_user(
            username="creator_user",
            email="creator@example.com",
            password="testpassword123",
            name="Creator User",
            is_varified=True,
        )

        # Create member user
        self.member = User.objects.create_user(
            username="member_user",
            email="member@example.com",
            password="testpassword123",
            name="Member User",
            is_varified=True,
        )

        # Create organization 1 (initial default for owner)
        self.org1 = Organization.objects.create(
            user=self.owner,
            created_by=self.owner,
            name="Alpha Org",
            email="alpha@example.com",
            is_default=True,
            is_initial_default=True,
            is_varified=True,
        )
        OrganizationMember.objects.create(organization=self.org1, user=self.owner, role="OWNER")
        self.owner.active_organization = self.org1
        self.owner.save(update_fields=["active_organization"])

        # Create organization 2 (target organization for switching)
        self.org2 = Organization.objects.create(
            user=self.owner,
            created_by=self.creator,
            name="Beta Org",
            email="beta@example.com",
            is_default=False,
            is_initial_default=False,
            is_varified=True,
        )
        OrganizationMember.objects.create(organization=self.org2, user=self.owner, role="OWNER")
        OrganizationMember.objects.create(organization=self.org2, user=self.member, role="EDITOR")

        # Create accepted invitation
        self.accepted_invite = OrganizationInvite.objects.create(
            organization=self.org2,
            email="accepted_invitee@example.com",
            role="VIEWER",
            token="token_accepted_123",
            invited_by=self.owner,
            expires_at=timezone.now() + timedelta(days=7),
            accepted_at=timezone.now() - timedelta(days=1),
        )

        # Create pending invitation (should NOT be included in associated emails)
        self.pending_invite = OrganizationInvite.objects.create(
            organization=self.org2,
            email="pending_invitee@example.com",
            role="VIEWER",
            token="token_pending_123",
            invited_by=self.owner,
            expires_at=timezone.now() + timedelta(days=7),
            accepted_at=None,
        )

    def test_get_organization_associated_emails(self):
        emails = get_organization_associated_emails(self.org2)
        # Expected: org email, owner email, creator email, member email, accepted invite email
        self.assertIn("beta@example.com", emails)
        self.assertIn("owner@example.com", emails)
        self.assertIn("creator@example.com", emails)
        self.assertIn("member@example.com", emails)
        self.assertIn("accepted_invitee@example.com", emails)

        # Pending invite email must NOT be included
        self.assertNotIn("pending_invitee@example.com", emails)

        # Deduplication test: add a member whose email matches org email with different case
        dup_user = User.objects.create_user(
            username="dup_user",
            email="BETA@EXAMPLE.COM",
            password="testpassword123",
        )
        OrganizationMember.objects.create(organization=self.org2, user=dup_user, role="VIEWER")
        emails_with_dup = get_organization_associated_emails(self.org2)
        lower_emails = [e.lower() for e in emails_with_dup]
        self.assertEqual(lower_emails.count("beta@example.com"), 1)

    @patch("apps.account.email.send_mail")
    def test_send_otp_multiple_recipients(self, mock_send_mail):
        recipients = ["user1@example.com", "user2@example.com", "user3@example.com"]
        success, error = send_otp(recipients, self.owner)

        self.assertTrue(success)
        self.assertIsNone(error)

        # Single OTP record created in database for user
        last_otp = OTP.objects.filter(user=self.owner).order_by("created_at").last()
        self.assertIsNotNone(last_otp)

        # send_mail called 3 times, once for each recipient
        self.assertEqual(mock_send_mail.call_count, 3)
        called_recipients = [call.args[3][0] for call in mock_send_mail.call_args_list]
        self.assertEqual(called_recipients, recipients)

        # All calls had the same OTP in the message
        for call in mock_send_mail.call_args_list:
            message_body = call.args[1]
            self.assertIn(str(last_otp.otp), message_body)

    @patch("apps.account.email.send_mail")
    def test_switch_organization_triggers_otp_to_all_associated_emails(self, mock_send_mail):
        self.client.force_authenticate(user=self.owner)

        # Request switch to org2 without OTP
        response = self.client.post(f"/api/sales/organization/{self.org2.id}/switch/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data.get("otp_required"))
        self.assertTrue(response.data.get("otp_sent"))
        self.assertIn("emails", response.data)

        emails = response.data["emails"]
        self.assertIn("beta@example.com", emails)
        self.assertIn("owner@example.com", emails)
        self.assertIn("creator@example.com", emails)
        self.assertIn("member@example.com", emails)
        self.assertIn("accepted_invitee@example.com", emails)
        self.assertNotIn("pending_invitee@example.com", emails)

        # Verify emails were dispatched via send_mail
        self.assertEqual(mock_send_mail.call_count, len(emails))

    def test_switch_organization_invalid_and_expired_otp(self):
        self.client.force_authenticate(user=self.owner)

        # 1. Invalid OTP
        OTP.objects.create(user=self.owner, otp=5555)
        res_invalid = self.client.post(
            f"/api/sales/organization/{self.org2.id}/switch/",
            {"otp": "9999"},
            format="json",
        )
        self.assertEqual(res_invalid.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Invalid OTP code", res_invalid.data["error"])

        # 2. Expired OTP (> 5 minutes old)
        OTP.objects.filter(user=self.owner).delete()
        expired_otp = OTP.objects.create(user=self.owner, otp=7777)
        OTP.objects.filter(id=expired_otp.id).update(
            created_at=timezone.now() - timedelta(minutes=10)
        )

        res_expired = self.client.post(
            f"/api/sales/organization/{self.org2.id}/switch/",
            {"otp": "7777"},
            format="json",
        )
        self.assertEqual(res_expired.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("OTP expired", res_expired.data["error"])

    def test_switch_organization_with_valid_otp(self):
        self.client.force_authenticate(user=self.owner)

        OTP.objects.create(user=self.owner, otp=1234)

        response = self.client.post(
            f"/api/sales/organization/{self.org2.id}/switch/",
            {"otp": "1234"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.active_organization_id, self.org2.id)
        self.assertEqual(response.data["organization_id"], self.org2.id)
        self.assertEqual(response.data["portfolio_id"], self.org2.id)

    def test_switch_portfolio_alias_url(self):
        self.client.force_authenticate(user=self.owner)

        OTP.objects.create(user=self.owner, otp=4321)

        # Use /api/sales/portfolio/<pk>/switch/
        response = self.client.post(
            f"/api/sales/portfolio/{self.org2.id}/switch/",
            {"otp": "4321"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.active_organization_id, self.org2.id)

    def test_switch_already_active_organization(self):
        self.client.force_authenticate(user=self.owner)
        # Owner is already active on org1
        response = self.client.post(f"/api/sales/organization/{self.org1.id}/switch/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["message"], "Already active on this organization")
        self.assertFalse(response.data.get("otp_required", False))


class CreditNoteFloatTotalTests(TestCase):
    def setUp(self):
        from apps.organization.sales.models import Client, Product

        self.user = User.objects.create_user(
            username="cn_user",
            email="cn@example.com",
            password="StrongPassword123!",
            name="CN User",
            is_varified=True,
        )
        self.org = Organization.objects.create(
            user=self.user,
            created_by=self.user,
            name="CN Org",
            email="cnorg@example.com",
            is_default=True,
            is_varified=True,
        )
        OrganizationMember.objects.create(organization=self.org, user=self.user, role="OWNER")
        self.user.active_organization = self.org
        self.user.save(update_fields=["active_organization"])

        self.sales_client = Client.objects.create(
            user=self.user,
            organization=self.org,
            client_name="Acme Client",
        )
        self.product = Product.objects.create(
            user=self.user,
            organization=self.org,
            name="Widget",
            rate=33.333,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_create_and_update_credit_note_with_float_total(self):
        from decimal import Decimal
        from apps.organization.sales.models import CreditNote

        # 0.1 + 0.2 = 0.30000000000000004 (classic IEEE 754 float artifact)
        payload = {
            "client": self.sales_client.id,
            "reason": "Price adjustment",
            "total_amount": 0.1 + 0.2,
            "products": [
                {"product": self.product.id, "quantity": 1, "price": 0.3},
            ],
        }
        res = self.client.post("/api/sales/credit-note/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        cn = CreditNote.objects.get(pk=res.data["credit_note_id"])
        self.assertEqual(cn.total_amount, Decimal("0.30"))

        # Update with float > 2 decimal places
        update_payload = {
            "total_amount": 123.4567,
            "products": [
                {"product": self.product.id, "quantity": 3, "price": 41.152},
            ],
        }
        res_put = self.client.put(f"/api/sales/credit-note/{cn.pk}/", update_payload, format="json")
        self.assertEqual(res_put.status_code, status.HTTP_200_OK, res_put.data)
        cn.refresh_from_db()
        self.assertEqual(cn.total_amount, Decimal("123.46"))


class InvoiceDeliveryChargeTests(TestCase):
    def setUp(self):
        from apps.organization.sales.models import Client, Product

        self.user = User.objects.create_user(
            username="inv_user",
            email="inv@example.com",
            password="StrongPassword123!",
            name="Inv User",
            is_varified=True,
        )
        self.org = Organization.objects.create(
            user=self.user,
            created_by=self.user,
            name="Inv Org",
            email="invorg@example.com",
            is_default=True,
            is_varified=True,
        )
        OrganizationMember.objects.create(organization=self.org, user=self.user, role="OWNER")
        self.user.active_organization = self.org
        self.user.save(update_fields=["active_organization"])

        self.sales_client = Client.objects.create(
            user=self.user,
            organization=self.org,
            client_name="Delivery Client",
            email_address="client@example.com",
            address_line_1="Kathmandu",
        )
        self.product = Product.objects.create(
            user=self.user,
            organization=self.org,
            name="Item A",
            rate=500.0,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_create_invoice_strips_delivery_charge_from_total(self):
        from apps.organization.sales.models import Invoice

        payload = {
            "bill_number": 101,
            "date": "2026-12-12",
            "client_type": "corporate",
            "client": self.sales_client.id,
            "payment_status": "DUE",
            "shipping_charge": 150.0,
            "total_amount": 1150.0,  # 1000 products + 150 delivery
            "products": [
                {"product": self.product.id, "quantity": 2, "rate": 500.0, "row_total": 1000.0}
            ],
        }
        res = self.client.post("/api/sales/invoice/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

        inv = Invoice.objects.get(pk=res.data["invoice_id"])
        self.assertEqual(inv.total_amount, 1000.0)
        self.assertEqual(inv.due_amount, 1000.0)
        self.assertEqual(inv.shipping_charge, 150.0)
        self.assertEqual(inv.invoice_status, "DUE")

    def test_legacy_invoice_with_delivery_in_total_displays_and_pays_excluding_delivery(self):
        from apps.organization.sales.models import Invoice, InvoiceProduct, Payment

        # Simulate an older invoice saved with total_amount = products (1000) + shipping (150)
        inv = Invoice.objects.create(
            user=self.user,
            organization=self.org,
            client=self.sales_client,
            client_type="corporate",
            bill_number=102,
            date=timezone.now(),
            total_amount=1150.0,
            due_amount=1150.0,
            shipping_charge=150.0,
            invoice_status="DUE",
        )
        InvoiceProduct.objects.create(
            user=self.user,
            organization=self.org,
            invoice=inv,
            product=self.product,
            quantity=2,
            rate=500.0,
            row_total=1000.0,
        )

        # GET must show total_amount excluding delivery (1000), keeping shipping_charge informational
        list_res = self.client.get("/api/sales/invoice/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        inv_data = next(item for item in list_res.data["data"] if item["id"] == inv.id)
        self.assertEqual(inv_data["total_amount"], 1000.0)
        self.assertEqual(inv_data["due_amount"], 1000.0)
        self.assertEqual(inv_data["shipping_charge"], 150.0)

        # Paying 1000 (total excluding delivery) marks the invoice PAID
        pay_res = self.client.post(
            "/api/sales/payment/",
            {
                "id": inv.id,
                "payment_method": "CASH",
                "amount_paid": 1000.0,
                "payment_date": "2026-12-12",
            },
            format="json",
        )
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK, pay_res.data)
        self.assertEqual(pay_res.data["invoice_status"], "PAID")
        self.assertEqual(pay_res.data["due_amount"], 0.0)
        self.assertEqual(pay_res.data["payment_status"], "PAID")

        # Editing payment down to 600 -> DUE (400), then back to 1000 -> PAID (0)
        payment = Payment.objects.get(invoice=inv)
        patch_partial = self.client.patch(
            f"/api/sales/payment/{payment.id}/",
            {"amount_paid": 600.0},
            format="json",
        )
        self.assertEqual(patch_partial.status_code, status.HTTP_200_OK)
        inv.refresh_from_db()
        self.assertEqual(inv.invoice_status, "DUE")
        self.assertEqual(inv.due_amount, 400.0)

        patch_paid = self.client.patch(
            f"/api/sales/payment/{payment.id}/",
            {"amount_paid": 1000.0},
            format="json",
        )
        self.assertEqual(patch_paid.status_code, status.HTTP_200_OK)
        inv.refresh_from_db()
        self.assertEqual(inv.invoice_status, "PAID")
        self.assertEqual(inv.due_amount, 0.0)

    def test_paid_excluding_delivery_is_not_marked_overdue_by_cron_or_get(self):
        from datetime import date
        from apps.organization.sales.models import Invoice, InvoiceProduct, Payment
        from apps.organization.sales.tasks import invoice_due_status

        inv = Invoice.objects.create(
            user=self.user,
            organization=self.org,
            client=self.sales_client,
            client_type="corporate",
            bill_number=103,
            date=timezone.now() - timedelta(days=10),
            due_date=date.today() - timedelta(days=2),
            total_amount=1150.0,
            due_amount=150.0,
            shipping_charge=150.0,
            invoice_status="DUE",
        )
        InvoiceProduct.objects.create(
            user=self.user,
            organization=self.org,
            invoice=inv,
            product=self.product,
            quantity=2,
            rate=500.0,
            row_total=1000.0,
        )
        Payment.objects.create(
            invoice=inv,
            amount_paid=1000.0,
            payment_status="PARTIALLY_PAID",
            payment_date=date.today() - timedelta(days=5),
            payment_method="CASH",
        )

        # Cron task must mark it PAID (not OVERDUE)
        invoice_due_status(user_id=self.user.id)
        inv.refresh_from_db()
        self.assertEqual(inv.invoice_status, "PAID")
        self.assertEqual(inv.due_amount, 0.0)
        self.assertEqual(inv.total_amount, 1000.0)

        # Even if an invoice was already stuck in OVERDUE with only delivery unpaid,
        # GET /api/sales/invoice/ reconciles and returns PAID with due_amount 0
        Invoice.objects.filter(pk=inv.pk).update(
            total_amount=1150.0, due_amount=150.0, invoice_status="OVERDUE"
        )
        list_res = self.client.get("/api/sales/invoice/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        inv_data = next(item for item in list_res.data["data"] if item["id"] == inv.id)
        self.assertEqual(inv_data["invoice_status"], "PAID")
        self.assertEqual(inv_data["due_amount"], 0.0)
        self.assertEqual(inv_data["total_amount"], 1000.0)


class VatSystemTests(TestCase):
    def setUp(self):
        from apps.organization.sales.models import Client, Product

        self.user = User.objects.create_user(
            username="vat_user",
            email="vat@example.com",
            password="StrongPassword123!",
            name="VAT User",
            is_varified=True,
        )
        self.org = Organization.objects.create(
            user=self.user,
            created_by=self.user,
            name="VAT Org",
            email="vatorg@example.com",
            is_default=True,
            is_varified=True,
        )
        OrganizationMember.objects.create(organization=self.org, user=self.user, role="OWNER")
        self.user.active_organization = self.org
        self.user.save(update_fields=["active_organization"])

        self.sales_client = Client.objects.create(
            user=self.user,
            organization=self.org,
            client_name="Nepal Buyer Pvt Ltd",
            email_address="buyer@example.com",
            address_line_1="Kathmandu",
            contact_no="9800000000",
            pan_number="123456789",
        )
        self.pan_product = Product.objects.create(
            user=self.user,
            organization=self.org,
            name="PAN Item",
            rate=500.0,
        )
        self.vatable_product = Product.objects.create(
            user=self.user,
            organization=self.org,
            name="VAT Item",
            rate=1000.0,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_product_defaults_non_vatable_and_can_be_toggled_vatable(self):
        self.assertFalse(self.vatable_product.is_vatable)
        self.assertEqual(self.vatable_product.vat_rate, 13.0)

        res = self.client.patch(
            f"/api/sales/products/{self.vatable_product.id}/",
            {"is_vatable": True},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertTrue(res.data["is_vatable"])
        self.assertEqual(res.data["vat_rate"], 13.0)

        # Invalid VAT rate rejected
        bad = self.client.patch(
            f"/api/sales/products/{self.vatable_product.id}/",
            {"vat_rate": 150.0},
            format="json",
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

    def test_previous_invoice_keeps_zero_vat_after_product_marked_vatable(self):
        from apps.organization.sales.models import Invoice

        # 1. Invoice created BEFORE product became vatable (PAN-only)
        old_res = self.client.post(
            "/api/sales/invoice/",
            {
                "bill_number": 201,
                "date": "2026-12-01",
                "client_type": "corporate",
                "client": self.sales_client.id,
                "payment_status": "PAID",
                "payment_method": "CASH",
                "total_amount": 1000.0,
                "products": [
                    {
                        "product": self.vatable_product.id,
                        "quantity": 1,
                        "rate": 1000.0,
                        "row_total": 1000.0,
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(old_res.status_code, status.HTTP_201_CREATED, old_res.data)
        old_inv = Invoice.objects.get(pk=old_res.data["invoice_id"])

        # 2. Now mark the product vatable (13%)
        self.vatable_product.is_vatable = True
        self.vatable_product.save(update_fields=["is_vatable"])

        # 3. Previous invoice MUST still have 0.00 VAT
        list_res = self.client.get("/api/sales/invoice/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        old_data = next(item for item in list_res.data["data"] if item["id"] == old_inv.id)
        self.assertEqual(old_data["vat_amount"], 0.0)
        self.assertFalse(old_data["is_vat_invoice"])
        self.assertEqual(old_data["total_amount"], 1000.0)
        self.assertEqual(old_data["products"][0]["vat_amount"], 0.0)

    def test_new_invoice_applies_13_percent_vat_only_to_vatable_products(self):
        from apps.organization.sales.models import Invoice

        self.vatable_product.is_vatable = True
        self.vatable_product.save(update_fields=["is_vatable"])

        # 2 * 1000 = 2000 (vatable -> 13% VAT = 260)
        # 1 * 500  = 500  (PAN-only -> 0% VAT = 0)
        # shipping = 150  (informational only, excluded from payable total)
        payload = {
            "bill_number": 202,
            "date": "2026-12-19",
            "client_type": "corporate",
            "client": self.sales_client.id,
            "payment_status": "DUE",
            "shipping_charge": 150.0,
            "total_amount": 2500.0,  # even if client sends pre-VAT subtotal, backend adds 13% VAT
            "products": [
                {
                    "product": self.vatable_product.id,
                    "quantity": 2,
                    "rate": 1000.0,
                    "row_total": 2000.0,
                },
                {
                    "product": self.pan_product.id,
                    "quantity": 1,
                    "rate": 500.0,
                    "row_total": 500.0,
                },
            ],
        }
        res = self.client.post("/api/sales/invoice/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)

        inv = Invoice.objects.get(pk=res.data["invoice_id"])
        self.assertEqual(inv.sub_total, 2500.0)
        self.assertEqual(inv.taxable_amount, 2000.0)
        self.assertEqual(inv.non_taxable_amount, 500.0)
        self.assertEqual(inv.vat_amount, 260.0)
        self.assertTrue(inv.is_vat_invoice)
        self.assertEqual(inv.total_amount, 2760.0)
        self.assertEqual(inv.due_amount, 2760.0)
        self.assertEqual(inv.shipping_charge, 150.0)

        # Paying 2760 (subtotal + 13% VAT, excluding delivery) marks invoice PAID
        pay_res = self.client.post(
            "/api/sales/payment/",
            {
                "id": inv.id,
                "payment_method": "CASH",
                "amount_paid": 2760.0,
                "payment_date": "2026-12-19",
            },
            format="json",
        )
        self.assertEqual(pay_res.status_code, status.HTTP_200_OK, pay_res.data)
        self.assertEqual(pay_res.data["invoice_status"], "PAID")
        self.assertEqual(pay_res.data["due_amount"], 0.0)

    def test_new_order_applies_13_percent_vat_only_to_vatable_products(self):
        from apps.organization.order_management.serializers import OrderWriteSerializer

        self.vatable_product.is_vatable = True
        self.vatable_product.save(update_fields=["is_vatable"])

        ser = OrderWriteSerializer(
            data={
                "client_type": "corporate",
                "client": self.sales_client.id,
                "shipping_charge": 150.0,
                "items": [
                    {"product": self.vatable_product.id, "quantity": 2, "unit_price": 1000.0},
                    {"product": self.pan_product.id, "quantity": 1, "unit_price": 500.0},
                ],
            }
        )
        self.assertTrue(ser.is_valid(), ser.errors)
        order = ser.save(user=self.user, organization=self.org)
        self.assertEqual(order.sub_total, 2500.0)
        self.assertEqual(order.taxable_amount, 2000.0)
        self.assertEqual(order.non_taxable_amount, 500.0)
        self.assertEqual(order.vat_amount, 260.0)
        self.assertTrue(order.is_vat_order)
        self.assertEqual(order.total_amount, 2760.0)




