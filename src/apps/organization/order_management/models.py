from django.db import models
from django.conf import settings
from django.utils import timezone
from uuid import uuid4

from apps.organization.sales.models import Product, Client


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

DELIVERED_BY_CHOICES = [
    ("SELF", "Delivered by Self / User"),
    ("OTHER", "Delivered by Delivery Company / Other"),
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
    Master order record initiated by a staff/admin for a O.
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
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="order_management_orders",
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
        null=True,
        blank=True,
        default="",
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
        help_text="Sum of all line-item row totals before VAT.",
    )
    taxable_amount = models.FloatField(
        default=0.0,
        help_text="Sum of vatable line-item row totals before VAT.",
    )
    non_taxable_amount = models.FloatField(
        default=0.0,
        help_text="Sum of non-vatable (PAN-only) line-item row totals.",
    )
    vat_amount = models.FloatField(
        default=0.0,
        help_text="Total VAT amount applied to vatable products (0.00 for PAN-only / legacy orders).",
    )
    is_vat_order = models.BooleanField(
        default=False,
        help_text="True when this order includes VAT on vatable products.",
    )
    discount_amount = models.FloatField(
        default=0.0,
        help_text="Total discount applied at order level.",
    )
    shipping_charge = models.FloatField(
        default=0.0,
        help_text="Delivery / shipping fee.",
    )
    delivered_by = models.CharField(
        max_length=20,
        choices=DELIVERED_BY_CHOICES,
        default="SELF",
        help_text="Who handles delivery: SELF (user collects fee) or OTHER (delivery company collects fee).",
    )
    total_amount = models.FloatField(
        default=0.0,
        help_text="Final payable amount to business = sub_total - discount_amount (+ shipping_charge if SELF).",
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
        """Recalculate sub_total, VAT breakdown, and total_amount from related items."""
        items = list(self.items.all())
        items_total = round(sum(float(item.row_total or 0.0) for item in items), 2)
        taxable = round(sum(float(item.row_total or 0.0) for item in items if item.is_vatable), 2)
        non_taxable = round(sum(float(item.row_total or 0.0) for item in items if not item.is_vatable), 2)
        vat_total = round(sum(float(item.vat_amount or 0.0) for item in items), 2)

        self.sub_total = items_total
        self.taxable_amount = taxable
        self.non_taxable_amount = non_taxable
        self.vat_amount = vat_total
        self.is_vat_order = vat_total > 0
        discount = float(self.discount_amount or 0.0)
        self.total_amount = max(0.0, round(items_total - discount + vat_total, 2))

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
    is_vatable = models.BooleanField(
        default=False,
        help_text="Snapshot of whether this item was vatable when ordered.",
    )
    vat_rate = models.FloatField(
        default=0.0,
        help_text="VAT percentage applied to this item (e.g. 13.0 for Nepal VAT, 0.0 for PAN-only).",
    )
    vat_amount = models.FloatField(
        default=0.0,
        help_text="VAT amount for this item (0.00 for non-vatable or legacy items).",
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
        self.row_total = round((self.unit_price - self.discount) * self.quantity, 2)
        if self.is_vatable:
            rate = float(self.vat_rate or 0.0)
            if rate <= 0.0:
                rate = float(getattr(self.product, "vat_rate", 13.0) or 13.0)
            self.vat_rate = rate
            self.vat_amount = round(self.row_total * rate / 100.0, 2)
        else:
            self.vat_rate = 0.0
            self.vat_amount = 0.0
        super().save(*args, **kwargs)
