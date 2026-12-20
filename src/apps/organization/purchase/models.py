from datetime import date, timedelta

import nepali_datetime

# Create your models here.
from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from apps.account.models import Organization


def get_fiscal_year():
    today = nepali_datetime.date.today()
    year = today.year
    if today.month < 4:  # Before Shrawan
        return f"{year - 1}/{str(year)[-2:]}"
    else:
        return f"{year}/{str(year + 1)[-2:]}"


class Category(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(null=True, blank=True)

    class Meta:
        db_table = '"purchase_data"."category"'

    def __str__(self):
        return self.name


class Product(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="purchase_product",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="purchase_products",
    )
    name = models.CharField(max_length=200, null=True, blank=True)
    category = models.ForeignKey(
        Category, on_delete=models.DO_NOTHING, null=True, blank=True
    )
    brand = models.CharField(max_length=100, null=True, blank=True)
    size = models.CharField(max_length=50, null=True, blank=True)
    color = models.CharField(max_length=100, null=True, blank=True)
    rate = models.FloatField(
        default=0.0,
        null=True,
        blank=True,
        help_text="Default purchase rate per unit.",
    )
    description = models.TextField(null=True, blank=True)
    is_vatable = models.BooleanField(
        default=False,
        help_text="Whether this purchase product is subject to VAT (False = PAN-only / non-VAT).",
    )
    vat_rate = models.FloatField(
        default=13.0,
        help_text="VAT percentage for Nepal (default 13%). Applied only when is_vatable is True.",
    )

    def get_row_total(self):
        return self.quantity * self.rate

    class Meta:
        db_table = '"purchase_data"."product"'
        verbose_name = "Purchase Products"
        constraints = [
            models.UniqueConstraint(
                fields=["name", "user", "organization", "category", "color"],
                name="unique_purchase_product_per_user",
            )
        ]


class Supplier(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="purchase_supplier",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="purchase_suppliers",
    )

    PROVINCES = [
        ("Province1", "Province1"),
        ("Province2", "Province2"),
        ("Province3", "Province3"),  # Fixed typo: "Proviance3" -> "Province3"
    ]

    # Basic Fields
    supplier_name = models.CharField(max_length=255, null=False, blank=False)
    address_line_1 = models.CharField(max_length=200)
    # client_logo = models.ImageField(
    #     default="default_logo.jpg", upload_to="company_logos"
    # )
    province = models.CharField(choices=PROVINCES, blank=True, max_length=100)
    postal_code = models.CharField(null=True, blank=True, max_length=100)
    contact_no = models.CharField(max_length=255, blank=True, null=True)
    email_address = models.CharField(
        null=True, blank=True, max_length=100
    )  # Fixed typo: "email_addrress" -> "email_address"
    pan_number = models.CharField(max_length=255, blank=True, null=True)
    vat_number = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(
        choices=(("Active", "Active"), ("Inactive", "Inactive")),
        max_length=255,
        null=True,
        blank=True,
    )
    TERMS = [
        ("7 Days", "7 Days"),
        ("14 Days", "14 Days"),
        ("30 Days", "30 Days"),
        ("45 Days", "45 Days"),
        ("60 Days", "60 Days"),
        ("70 Days", "70 Days"),
        ("90 Days", "90 Days"),
    ]
    payment_terms = models.CharField(
        max_length=50,
        choices=TERMS,
        default="7 Days",
        null=True,
        blank=True,
    )
    # Utility Fields
    remarks = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = '"purchase_data"."supplier"'
        verbose_name = "Purchase Supplier Information"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["user", "supplier_name"],
                name="unique_purchase_supplier_names",
            )
        ]

    def save(self, *args, **kwargs):
        """
        Save method that uses session-stored encryption key
        Pass request object in kwargs to enable encryption
        """
        try:
            request = kwargs.pop("request", None)

            self.updated_at = timezone.localtime(timezone.now())

            if request:
                if settings.ENABLE_ENCRYPTION:
                    actual_key = self.get_session_encryption_key(request)
                    self._encrypt_fields(actual_key)

            super().save(*args, **kwargs)
            print(f"Client saved successfully with ID: {self.pk}")

        except Exception as e:
            print(f"Error saving client: {e}")
            import traceback

            traceback.print_exc()
            raise

    def __str__(self):
        return f"{self.unique_id}-{self.status}"


class PurchaseOrder(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="purchase_orders",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="purchase_order",
    )
    fiscal_year = models.CharField(max_length=9, editable=False, blank=True)

    TERMS = [
        ("7 Days", "7 Days"),
        ("14 Days", "14 Days"),
        ("30 Days", "30 Days"),
        ("45 Days", "45 Days"),
        ("60 Days", "60 Days"),
        ("70 Days", "70 Days"),
        ("90 Days", "90 Days"),
    ]
    PAYMENT_TERMS = {
        "7 Days": timedelta(days=7),
        "14 Days": timedelta(days=14),
        "30 Days": timedelta(days=30),
        "45 Days": timedelta(days=45),
        "60 Days": timedelta(days=60),
        "70 Days": timedelta(days=70),
        "90 Days": timedelta(days=90),
    }

    STATUS = [
        ("PENDING", "PENDING"),
        ("PARTIALLY_RECEIVED", "PARTIALLY_RECEIVED"),
        ("RECEIVED", "RECEIVED"),
        ("CANCELLED", "CANCELLED"),
    ]

    # Basic Fields
    date = models.DateTimeField(null=True, blank=True)
    purchase_order_number = models.IntegerField("Purchase Order No.")
    due_date = models.DateField(null=True, blank=True)
    due_amount = models.FloatField(null=True, blank=True)
    remarks = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    payment_terms = models.CharField(
        choices=TERMS, max_length=255, null=True, blank=True
    )
    purchase_status = models.CharField(
        choices=STATUS, max_length=255, null=True, blank=True
    )

    # Supplier side
    supplier = models.ForeignKey(
        Supplier,
        blank=True,
        null=True,
        on_delete=models.DO_NOTHING,
        related_name="purchase_orders",
    )
    supplier_type = models.CharField(max_length=100, default="corporate")
    contact_person = models.CharField(max_length=50, null=True, blank=True)
    sub_total = models.FloatField(default=0.0, null=True, blank=True)
    taxable_amount = models.FloatField(default=0.0, null=True, blank=True)
    non_taxable_amount = models.FloatField(default=0.0, null=True, blank=True)
    vat_amount = models.FloatField(default=0.0, null=True, blank=True)
    total_amount = models.FloatField(null=False, blank=False)
    shipping_charge = models.FloatField(null=True, blank=True)

    @property
    def total_paid_amount(self):
        return self.payments.aggregate(total=Sum("amount_paid"))["total"] or 0

    def save(self, *args, **kwargs):
        if not self.fiscal_year:
            self.fiscal_year = get_fiscal_year()
        if self.payment_terms:
            self.due_date = date.today() + self.PAYMENT_TERMS[self.payment_terms]
        super().save(*args, **kwargs)

    class Meta:
        managed = True
        db_table = '"purchase_data"."purchase_order"'
        verbose_name = "Purchase Order"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["purchase_order_number", "user", "fiscal_year"],
                name="unique_po_number_per_user",
            ),
        ]


class PurchaseOrderProduct(models.Model):
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, null=True, blank=True
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True
    )
    product = models.ForeignKey(
        "Product", blank=True, null=True, on_delete=models.DO_NOTHING
    )
    quantity = models.FloatField(default=1.0)
    purchase = models.ForeignKey(
        "PurchaseOrder", on_delete=models.CASCADE, related_name="products"
    )
    rate = models.FloatField(null=False, blank=False)
    row_total = models.FloatField(null=False, blank=False)
    is_vatable = models.BooleanField(default=False)
    vat_rate = models.FloatField(default=0.0)
    vat_amount = models.FloatField(default=0.0)

    class Meta:
        db_table = '"purchase_data"."purchase_order_product"'


PAYMENT_CHOICES = [
    ("CASH", "CASH"),
    ("BANK TRANSFER", "BANK TRANSFER"),
    ("CHEQUE", "CHEQUE"),
    ("KHALTI", "KHALTI"),
    ("ESEWA", "ESEWA"),
    ("CONNECTIPS", "CONNECTIPS"),
]

PAYMENT_STATUS = [("PARTIALLY_PAID", "PARTIALLY_PAID"), ("FULLY_PAID", "FULLY_PAID")]

PAYMENT_TYPE_CHOICES = [
    ("invoice", "Invoice Payment"),
    ("purchase", "Purchase Payment"),
]


class Payment(models.Model):
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, null=True, blank=True
    )
    purchase = models.ForeignKey(
        PurchaseOrder, on_delete=models.CASCADE, related_name="payment"
    )
    payment_type = models.CharField(
        max_length=200, null=True, blank=True, choices=PAYMENT_TYPE_CHOICES
    )
    amount_paid = models.FloatField()
    payment_date = models.DateTimeField(auto_now_add=True)
    payment_status = models.CharField(
        max_length=50, choices=PAYMENT_STATUS, null=True, blank=True
    )
    payment_method = models.CharField(
        max_length=50, choices=PAYMENT_CHOICES, null=True, blank=True
    )
    remarks = models.TextField(blank=True, null=True)

    class Meta:
        db_table = '"purchase_data"."payment"'
        verbose_name = "Payments"  # Human readable name for admin
        verbose_name_plural = "Purchases"
        ordering = ("-payment_date",)

        def __str__(self):
            return f"Payment of {self.amount_paid} on {self.payment_date} for Purchase{self.purchase.id}"

    TRANSACTION_TYPES = [
        ("CREDIT", "Credit"),
        ("DEBIT", "Debit"),
    ]
