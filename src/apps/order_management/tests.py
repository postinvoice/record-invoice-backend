from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

from apps.sales.models import Client, Product, Invoice
from apps.order_management.models import Order

User = get_user_model()


class OrderManagementClientTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="testuser@example.com",
            username="testuser",
            password="Password123!",
        )
        self.client_user = APIClient()
        self.client_user.force_authenticate(user=self.user)

        self.corporate_client = Client.objects.create(
            user=self.user,
            client_name="Acme Corp",
            address_line_1="123 Corporate St",
            contact_no="9800000000",
            pan_number="123456789",
            email_address="acme@corp.com",
            province="Province1",
        )

        self.product = Product.objects.create(
            user=self.user,
            name="Test Widget",
            unique_id="WIDGET123",
        )

    def test_create_corporate_order(self):
        payload = {
            "client_type": "corporate",
            "client": self.corporate_client.id,
            "items": [
                {
                    "product": self.product.id,
                    "quantity": 2,
                    "unit_price": 150.0,
                    "discount": 0.0,
                }
            ],
            "address_line_1": "123 Corporate St",
        }
        response = self.client_user.post("/api/orders/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["client_type"], "corporate")
        self.assertEqual(response.data["client"], self.corporate_client.id)
        self.assertEqual(response.data["client_name"], "Acme Corp")
        self.assertEqual(response.data["client_phone"], "9800000000")

        # Verify sales invoice sync
        order = Order.objects.get(pk=response.data["id"])
        invoice = Invoice.objects.filter(remarks=f"Order Ref: {order.order_number}").first()
        self.assertIsNotNone(invoice)
        self.assertEqual(invoice.client_type, "corporate")
        self.assertEqual(invoice.client, self.corporate_client)

    def test_create_retailer_order(self):
        payload = {
            "client_type": "retailer",
            "client_name": "John Retailer",
            "client_phone": "9811111111",
            "address_line_1": "456 Retailer St",
            "items": [
                {
                    "product": self.product.id,
                    "quantity": 1,
                    "unit_price": 100.0,
                    "discount": 0.0,
                }
            ],
        }
        response = self.client_user.post("/api/orders/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["client_type"], "retailer")
        self.assertIsNone(response.data["client"])
        self.assertEqual(response.data["client_name"], "John Retailer")

        order = Order.objects.get(pk=response.data["id"])
        invoice = Invoice.objects.filter(remarks=f"Order Ref: {order.order_number}").first()
        self.assertIsNotNone(invoice)
        self.assertEqual(invoice.client_type, "retailer")
        self.assertIsNone(invoice.client)
        self.assertEqual(invoice.retailer_name, "John Retailer")

    def test_corporate_order_requires_client_fk(self):
        payload = {
            "client_type": "corporate",
            "client_name": "No FK Corp",
            "items": [
                {
                    "product": self.product.id,
                    "quantity": 1,
                    "unit_price": 100.0,
                }
            ],
        }
        response = self.client_user.post("/api/orders/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("client", response.data)

