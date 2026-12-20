from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.account.models import Organization, User


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class PurchaseProductVatTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(
            username="purch_owner",
            email="purch@example.com",
            password="StrongPassword123!",
            name="Restaurant Owner",
            is_varified=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

        org_res = self.client.post(
            "/api/organizations/",
            {
                "name": "Cafe Kitchen",
                "organization_name": "Cafe Kitchen Pvt Ltd",
                "business_category": "Restaurant / Cafe",
                "system_type": "RESTAURANT",
            },
            format="json",
        )
        self.assertEqual(org_res.status_code, status.HTTP_201_CREATED, org_res.data)
        self.org = Organization.objects.get(pk=org_res.data["id"])
        self.client.credentials(HTTP_X_ORGANIZATION_ID=str(self.org.id))

    def test_purchase_product_vat_and_purchase_order_totals(self):
        # 1. Single purchase product creation WITHOUT category (VAT product)
        oil_res = self.client.post(
            "/api/purchase/product/",
            {
                "name": "Cooking Oil",
                "brand": "Dhara",
                "size": "1L",
                "rate": 1000.0,
                "is_vatable": True,
                "vat_rate": 13.0,
                "description": "Sunflower oil for kitchen",
            },
            format="json",
        )
        self.assertEqual(oil_res.status_code, status.HTTP_201_CREATED, oil_res.data)
        self.assertTrue(oil_res.data["is_vatable"])
        self.assertEqual(oil_res.data["vat_rate"], 13.0)
        self.assertEqual(oil_res.data["rate"], 1000.0)
        oil_id = oil_res.data["id"]

        # 2. Bulk purchase product creation (PAN non-VAT product)
        bulk_res = self.client.post(
            "/api/purchase/product/",
            {
                "products": [
                    {
                        "name": "Fresh Potatoes",
                        "rate": 500.0,
                        "is_vatable": False,
                    }
                ]
            },
            format="json",
        )
        self.assertEqual(bulk_res.status_code, status.HTTP_201_CREATED, bulk_res.data)
        self.assertIsInstance(bulk_res.data, list)
        potato_id = bulk_res.data[0]["id"]
        self.assertFalse(bulk_res.data[0]["is_vatable"])

        # 3. PATCH product to toggle VAT on and back off
        patch_res = self.client.patch(
            f"/api/purchase/product/{potato_id}/",
            {"is_vatable": True, "vat_rate": 13.0},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertTrue(patch_res.data["is_vatable"])

        patch_back = self.client.patch(
            f"/api/purchase/product/{potato_id}/",
            {"is_vatable": False},
            format="json",
        )
        self.assertEqual(patch_back.status_code, status.HTTP_200_OK)
        self.assertFalse(patch_back.data["is_vatable"])

        # 4. Create PurchaseOrder mixing VAT (2.5 x 1000 = 2500 + 325 VAT) and PAN (2 x 500 = 1000)
        po_res = self.client.post(
            "/api/purchase/purchase/",
            {
                "supplier_type": "Retailers",
                "retailer_name": "Kalimati Mart",
                "purchase_order_number": 501,
                "date": "2026-12-20",
                "payment_status": "PAID",
                "payment_method": "CASH",
                "total_amount": 0,  # Server computes authoritative VAT total
                "products": [
                    {"product": oil_id, "quantity": 2.5, "rate": 1000.0},
                    {"product": potato_id, "quantity": 2, "rate": 500.0},
                ],
            },
            format="json",
        )
        self.assertEqual(po_res.status_code, status.HTTP_201_CREATED, po_res.data)
        self.assertEqual(po_res.data["sub_total"], 3500.0)
        self.assertEqual(po_res.data["taxable_amount"], 2500.0)
        self.assertEqual(po_res.data["non_taxable_amount"], 1000.0)
        self.assertEqual(po_res.data["vat_amount"], 325.0)
        self.assertEqual(po_res.data["total_amount"], 3825.0)
