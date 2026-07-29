from django.db import models
from django.conf import settings
from django.utils import timezone
from uuid import uuid4

from apps.sales.models import Product, Client


CLIENT_TYPE_CHOICES = [
    ("corporate", "Corporate"),
    ("retailer", "Retailer"),
]

ORDER_STATUS_CHOICES = [
    ("PENDING", "Pending"),
    ("CONFIRMED", "Confirmed"),
    ("PROCESSING", "Processing"),
    ("SHIPPED", "Shipped"),
    ("DELIVERED", "Delivered"),
    ("CANCELLED", "Cancelled"),
    ("RETURNED", "Returned"),
]

PAYMENT_METHOD_CHOICES = [
    ("CASH", "Cash"),
    ("BANK_TRANSFER", "Bank Transfer"),
    ("ESEWA", "eSewa"),
    ("KHALTI", "Khalti"),
    ("CONNECTIPS", "ConnectIPS"),
    ("CHEQUE", "Cheque"),
    ("COD", "Cash on Delivery"),
]

PAYMENT_STATUS_CHOICES = [
    ("UNPAID", "Unpaid"),
    ("PARTIALLY_PAID", "Partially Paid"),
    ("FULLY_PAID", "Fully Paid"),
]

PRIORITY_CHOICES = [
    ("LOW", "Low"),
    ("NORMAL", "Normal"),
    ("HIGH", "High"),
    ("URGENT", "Urgent"),
]

DELIVERY_TYPE_CHOICES = [
    ("STANDARD", "Standard Delivery"),
    ("EXPRESS", "Express Delivery"),
    ("SAME_DAY", "Same Day Delivery"),
    ("PICKUP", "Customer Pickup"),
]

PAYMENT_TERMS_CHOICES = [
    ("7 Days", "7 Days"),
    ("14 Days", "14 Days"),
    ("30 Days", "30 Days"),
    ("45 Days", "45 Days"),
    ("60 Days", "60 Days"),
    ("70 Days", "70 Days"),
    ("90 Days", "90 Days"),
]


class Order(models.Model):
    """
    Master order record initiated by a staff/admin for a client.
    Supports both Corporate clients (linked via Client foreign key)
    and Retailer clients (store inline details or walk-in/phone orders).
    Products are stored in the related OrderItem model.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
        help_text="Staff member who created this order.",
    )

    # ── Order Identity ──────────────────────────────────────────────────
    order_number = models.CharField(
        max_length=30,
        unique=True,
        editable=False,
        help_text="Auto-generated unique order reference number.",
    )
    unique_id = models.CharField(max_length=100, null=True, blank=True, editable=False)

    # ── Client / Customer Information ───────────────────────────────────
    client_type = models.CharField(
        max_length=50,
        choices=CLIENT_TYPE_CHOICES,
        default="corporate",
        help_text="Type of client: corporate (selects Client FK) or retailer.",
    )
    client = models.ForeignKey(
        Client,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
        help_text="Foreign key to Client model if client_type is corporate.",
    )
    invoice = models.OneToOneField(
        "sales.Invoice",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order",
        help_text="Sales invoice generated for this order.",
    )
    client_name = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Full name of the client / customer or retailer.",
    )
    client_phone = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        help_text="Primary contact phone number (e.g. 98XXXXXXXX).",
    )
    client_email = models.EmailField(
        null=True,
        blank=True,
        help_text="Optional email address for order confirmation.",
    )
    client_pan = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        help_text="Client PAN number for invoicing purposes.",
    )

    # ── Delivery / Shipping Address ─────────────────────────────────────
    address_line_1 = models.CharField(
        max_length=255,
        help_text="Street / locality / tole.",
    )
    address_line_2 = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Landmark, building name, floor, etc.",
    )
    city = models.CharField(
        max_length=100,
        default="Kathmandu",
        help_text="City / municipality.",
    )
    district = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text="District (e.g. Kathmandu, Lalitpur).",
    )
    province = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text="Province number or name.",
    )
    postal_code = models.CharField(max_length=20, null=True, blank=True)

    # ── Order Details ───────────────────────────────────────────────────
    order_status = models.CharField(
        max_length=20,
        choices=ORDER_STATUS_CHOICES,
        default="PENDING",
    )
    priority = models.CharField(
        max_length=10,
        choices=PRIORITY_CHOICES,
        default="NORMAL",
    )
    delivery_type = models.CharField(
        max_length=20,
        choices=DELIVERY_TYPE_CHOICES,
        default="STANDARD",
    )
    expected_delivery_date = models.DateField(
        null=True,
        blank=True,
        help_text="Estimated delivery / dispatch date.",
    )

    # ── Financials ──────────────────────────────────────────────────────
    sub_total = models.FloatField(
        default=0.0,
        help_text="Sum of all line-item row totals.",
    )
    discount_amount = models.FloatField(
        default=0.0,
        help_text="Total discount applied at order level.",
    )
    shipping_charge = models.FloatField(
        default=0.0,
        help_text="Delivery / shipping fee.",
    )
    tax_amount = models.FloatField(
        default=0.0,
        help_text="Tax (VAT / GST) applied on the order.",
    )
    total_amount = models.FloatField(
        default=0.0,
        help_text="Final payable amount = sub_total - discount + shipping + tax.",
    )
    amount_paid = models.FloatField(
        default=0.0,
        help_text="Amount already collected / paid.",
    )
    due_amount = models.FloatField(
        default=0.0,
        help_text="Remaining amount to be collected.",
    )

    # ── Payment ─────────────────────────────────────────────────────────
    payment_method = models.CharField(
        max_length=30,
        choices=PAYMENT_METHOD_CHOICES,
        default="CASH",
        null=True,
        blank=True,
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default="UNPAID",
    )
    payment_terms = models.CharField(
        max_length=50,
        choices=PAYMENT_TERMS_CHOICES,
        default="7 Days",
        null=True,
        blank=True,
        help_text="Terms for invoice due date calculation.",
    )

    # ── Notes & References ───────────────────────────────────────────────
    remarks = models.TextField(
        null=True,
        blank=True,
        help_text="Internal notes / delivery instructions.",
    )
    reference_number = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text="External reference (e.g. customer's PO number).",
    )

    # ── Timestamps ───────────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = '"order_data"."order"'
        verbose_name = "Order"
        verbose_name_plural = "Orders"
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.order_number} — {self.client_name}"

    def _generate_order_number(self):
        uid = str(uuid4()).split("-")[4]
        return f"ORD-{uid.upper()}"

    def calculate_totals(self):
        """Recalculate sub_total, total_amount and due_amount from related items."""
        items_total = sum(item.row_total for item in self.items.all())
        self.sub_total = items_total
        self.total_amount = (
            items_total - self.discount_amount + self.shipping_charge + self.tax_amount
        )
        self.due_amount = max(self.total_amount - self.amount_paid, 0)

    def save(self, *args, **kwargs):
        if not self.order_number:
            self.order_number = self._generate_order_number()
            self.unique_id = str(uuid4()).split("-")[4]
        self.updated_at = timezone.localtime(timezone.now())
        super().save(*args, **kwargs)


class OrderItem(models.Model):
    """
    A single product line within an Order.
    References the shared Product catalogue in the sales app.
    """

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
        help_text="Parent order.",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="order_items",
        help_text="Product selected from the sales product catalogue.",
    )
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.FloatField(
        help_text="Agreed selling price per unit.",
    )
    discount = models.FloatField(
        default=0.0,
        help_text="Per-unit discount amount.",
    )
    row_total = models.FloatField(
        editable=False,
        default=0.0,
        help_text="(unit_price - discount) × quantity",
    )
    notes = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Special instructions for this item.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = '"order_data"."order_item"'
        verbose_name = "Order Item"
        verbose_name_plural = "Order Items"

    def __str__(self):
        return f"{self.product.name} × {self.quantity} (Order: {self.order.order_number})"

    def save(self, *args, **kwargs):
        self.row_total = (self.unit_price - self.discount) * self.quantity
        super().save(*args, **kwargs)
