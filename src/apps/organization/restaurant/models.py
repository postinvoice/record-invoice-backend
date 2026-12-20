import secrets
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.account.models import Organization
from apps.organization.sales.models import Invoice, Product


def generate_table_qr_token():
    """Return an unguessable, URL-safe token for a table's QR code."""
    return f"tbl_{secrets.token_urlsafe(12)}"


def generate_session_code():
    return f"SES-{secrets.token_hex(3).upper()}"


class RestaurantTable(models.Model):
    STATUS_CHOICES = [
        ("AVAILABLE", "Available"),
        ("OCCUPIED", "Full / Occupied"),
        ("BILL_REQUESTED", "Bill Requested"),
        ("RESERVED", "Reserved"),
        ("UNAVAILABLE", "Not Available"),
    ]

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="restaurant_tables",
    )
    name = models.CharField(max_length=100, help_text="e.g. Table 1, Bench A, Rooftop 4")
    area = models.CharField(max_length=100, blank=True, default="Main Hall")
    capacity = models.PositiveIntegerField(default=4)
    qr_token = models.CharField(
        max_length=64,
        unique=True,
        default=generate_table_qr_token,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="AVAILABLE",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"restaurant_data"."restaurant_table"'
        ordering = ["area", "name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"],
                name="uniq_restaurant_table_per_org",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.organization.name})"


class MenuCategory(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="menu_categories",
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    display_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"restaurant_data"."menu_category"'
        ordering = ["display_order", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"],
                name="uniq_menu_category_per_org",
            ),
        ]

    def __str__(self):
        return self.name


class MenuItem(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="menu_items",
    )
    category = models.ForeignKey(
        MenuCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="restaurant_menu_items",
        help_text="Linked sales product used when generating invoices at checkout.",
    )
    name = models.CharField(max_length=200)
    item_code = models.CharField(
        max_length=32,
        blank=True,
        default="",
        db_index=True,
        help_text="Short hardcopy menu code (e.g. 101, M01) for quick Scan & Order search.",
    )
    description = models.TextField(blank=True, default="")
    price = models.FloatField(default=0.0)
    is_vatable = models.BooleanField(default=False)
    vat_rate = models.FloatField(default=13.0)
    is_veg = models.BooleanField(default=True)
    is_available = models.BooleanField(default=True)
    prep_time_mins = models.PositiveIntegerField(default=0)
    image_url = models.TextField(blank=True, default="")
    enroll_count = models.PositiveIntegerField(
        default=0,
        db_index=True,
        help_text="Number of times customers clicked/ordered this menu item (powers Quick Menu).",
    )
    display_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"restaurant_data"."menu_item"'
        ordering = ["display_order", "item_code", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "item_code"],
                condition=~Q(item_code=""),
                name="uniq_menu_item_code_per_org",
            ),
        ]

    def __str__(self):
        return f"{self.name} (Rs {self.price})"


class TableSession(models.Model):
    STATUS_CHOICES = [
        ("OPEN", "Open"),
        ("BILL_REQUESTED", "Bill Requested"),
        ("CLOSED", "Closed"),
    ]

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="table_sessions",
    )
    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.CASCADE,
        related_name="sessions",
    )
    session_code = models.CharField(max_length=32, default=generate_session_code)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="OPEN")
    customer_name = models.CharField(max_length=150, blank=True, default="")
    customer_phone = models.CharField(max_length=30, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    invoice = models.OneToOneField(
        Invoice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="restaurant_session",
    )
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = '"restaurant_data"."table_session"'
        ordering = ["-opened_at"]

    def __str__(self):
        return f"{self.session_code} — {self.table.name} ({self.status})"

    def compute_totals(self):
        """Aggregate subtotal, VAT breakdown, and grand total across non-cancelled KOTs."""
        items = KitchenOrderItem.objects.filter(
            kitchen_order__session=self
        ).exclude(kitchen_order__status="CANCELLED")
        sub_total = 0.0
        taxable = 0.0
        non_taxable = 0.0
        vat_amount = 0.0
        item_count = 0
        for item in items:
            row = float(item.row_total or 0.0)
            sub_total += row
            item_count += int(item.quantity or 0)
            if item.is_vatable:
                taxable += row
                vat_amount += float(item.vat_amount or 0.0)
            else:
                non_taxable += row
        sub_total = round(sub_total, 2)
        taxable = round(taxable, 2)
        non_taxable = round(non_taxable, 2)
        vat_amount = round(vat_amount, 2)
        return {
            "item_count": item_count,
            "sub_total": sub_total,
            "taxable_amount": taxable,
            "non_taxable_amount": non_taxable,
            "vat_amount": vat_amount,
            "total_amount": round(sub_total + vat_amount, 2),
        }


class KitchenOrder(models.Model):
    STATUS_CHOICES = [
        ("PENDING", "Pending Confirmation"),
        ("CONFIRMED", "Confirmed"),
        ("PREPARING", "Preparing"),
        ("READY", "Ready to Serve"),
        ("SERVED", "Served"),
        ("CANCELLED", "Cancelled"),
    ]
    SOURCE_CHOICES = [
        ("CUSTOMER_QR", "Customer QR"),
        ("STAFF", "Staff"),
    ]

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="kitchen_orders",
    )
    session = models.ForeignKey(
        TableSession,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.CASCADE,
        related_name="kitchen_orders",
    )
    kot_number = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="PENDING")
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="CUSTOMER_QR")
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"restaurant_data"."kitchen_order"'
        ordering = ["-created_at"]

    def __str__(self):
        return f"KOT #{self.kot_number} — {self.table.name} ({self.status})"


class KitchenOrderItem(models.Model):
    kitchen_order = models.ForeignKey(
        KitchenOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_items",
    )
    item_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.FloatField(default=0.0)
    row_total = models.FloatField(default=0.0)
    is_vatable = models.BooleanField(default=False)
    vat_rate = models.FloatField(default=0.0)
    vat_amount = models.FloatField(default=0.0)
    notes = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = '"restaurant_data"."kitchen_order_item"'
        ordering = ["id"]

    def save(self, *args, **kwargs):
        self.row_total = round(float(self.unit_price or 0.0) * int(self.quantity or 0), 2)
        if self.is_vatable:
            rate = float(self.vat_rate or 13.0)
            self.vat_rate = rate
            self.vat_amount = round(self.row_total * rate / 100.0, 2)
        else:
            self.vat_rate = 0.0
            self.vat_amount = 0.0
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.item_name} x {self.quantity}"


class TableServiceRequest(models.Model):
    REQUEST_TYPE_CHOICES = [
        ("CALL_WAITER", "Call"),
        ("TIME_INQUIRY", "How long does it take?"),
        ("WATER", "Need Water"),
        ("CLEAN_TABLE", "Clean Table"),
        ("CUTLERY", "Spoon / Cutlery"),
        ("OTHER", "Other"),
    ]
    STATUS_CHOICES = [
        ("OPEN", "Open"),
        ("ACKNOWLEDGED", "Acknowledged"),
        ("RESOLVED", "Resolved"),
    ]

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="table_service_requests",
    )
    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.CASCADE,
        related_name="service_requests",
    )
    session = models.ForeignKey(
        TableSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_requests",
    )
    request_type = models.CharField(
        max_length=24,
        choices=REQUEST_TYPE_CHOICES,
        default="CALL_WAITER",
    )
    label = models.CharField(max_length=100, blank=True, default="")
    message = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="OPEN",
        db_index=True,
    )
    staff_reply = models.CharField(max_length=255, blank=True, default="")
    eta_mins = models.PositiveIntegerField(null=True, blank=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"restaurant_data"."table_service_request"'
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.table.name} — {self.request_type} ({self.status})"
