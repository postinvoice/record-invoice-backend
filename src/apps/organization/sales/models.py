from django.db import models
from django.utils.translation import gettext as _
from django.template.defaultfilters import slugify

from apps.account.models import Organization
from django.conf import settings

from django.utils.text import slugify
from django.urls import reverse
from django.conf import settings
from django.utils import timezone
import secrets
from uuid import uuid4
import nepali_datetime
import datetime
from datetime import date

# from apps.account.models import UserEncryptionKey
# from apps.aes.aes import encrypt_text
# from apps.aes.aes import encrypt_text, decrypt_text, unwrap_key

# from apps.account.models import UserEncryptionKey
import base64

# from apps.utils.clients_utils import decrypt_client_data
from django.db.models import Sum
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from uuid import uuid4
# from apps.aes.aes import encrypt_text, decrypt_text, unwrap_key
# from apps.account.models import UserEncryptionKey


PAYMENT_CHOICES = [
    ("CASH", "CASH"),
    ("BANK TRANSFER", "BANK TRANSFER"),
    ("CHEQUE", "CHEQUE"),
    ("KHALTI", "KHALTI"),
    ("ESEWA", "ESEWA"),
    ("CONNECTIPS", "CONNECTIPS"),
    ("YTO", "YTP"),
    ("CREDIT NOTE", "CREDIT NOTE"),
]

PAYMENT_STATUS = [("PARTIALLY_PAID", "PARTIALLY_PAID"), ("FULLY_PAID", "FULLY_PAID")]

PAYMENT_TYPE_CHOICES = [
    ("invoice", "Invoice Payment"),
    ("purchase", "Purchase Payment"),
]


def get_nepal_fiscal_year_from_ad(ad_date):
    target_date = ad_date.date() if isinstance(ad_date, datetime.datetime) else ad_date
    bs_date = nepali_datetime.date.from_datetime_date(target_date)

    year = bs_date.year
    month = bs_date.month

    if month < 4:  # Before Shrawan (BS month 4)
        return f"{year - 1}/{str(year)[-2:]}"
    else:
        return f"{year}/{str(year + 1)[-2:]}"



def get_nepal_fiscal_year():
    today = nepali_datetime.date.today()
    year = today.year
    if today.month < 4:  # Before Shrawan
        return f"{year - 1}/{str(year)[-2:]}"
    else:
        return f"{year}/{str(year + 1)[-2:]}"


class Product(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="user organization",
        related_name="sales_products",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="sales_product",
    )
    # Slave Model
    name = models.CharField(max_length=255)
    brand = models.CharField(max_length=100, null=True, blank=True)
    size = models.CharField(max_length=60, null=True, blank=True)
    color = models.CharField(max_length=100, null=True, blank=True)
    rate = models.FloatField(
        default=0.0,
        null=True,
        blank=True,
        help_text="Default selling price / rate per unit.",
    )
    purchase_rate = models.FloatField(
        default=0.0,
        null=True,
        blank=True,
        help_text="Default purchase / cost price per unit (used in Department Store unified catalog).",
    )
    mrp = models.FloatField(
        null=True,
        blank=True,
        help_text="Maximum Retail Price (MRP) displayed to customers.",
    )
    net_weight = models.CharField(
        max_length=50,
        null=True,
        blank=True,
        help_text="Net weight or volume (e.g. 500g, 1L).",
    )
    ingredients = models.TextField(
        null=True,
        blank=True,
        help_text="Ingredients, materials, or composition for customer label.",
    )
    description = models.TextField(
        null=True,
        blank=True,
        help_text="Customer-facing description explaining what the product is.",
    )
    where_to_buy = models.TextField(
        null=True,
        blank=True,
        help_text="Where customers can purchase this product (outlets, stores, website).",
    )
    extra_attributes = models.JSONField(
        default=dict,
        blank=True,
        help_text="Category-specific product attributes (e.g. fabric, battery, warranty, allergens).",
    )
    is_vatable = models.BooleanField(
        default=False,
        help_text="Whether this product is subject to VAT (False = PAN-only / non-VAT).",
    )
    vat_rate = models.FloatField(
        default=13.0,
        help_text="VAT percentage for Nepal (default 13%). Applied only when is_vatable is True.",
    )
    status = models.BooleanField(default=True)
    # Utility fields
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    unique_id = models.CharField(null=True, blank=True, max_length=100)
    slug = models.SlugField(max_length=500, unique=True, null=True, blank=True)

    class Meta:
        managed = True
        db_table = '"sales_data"."product"'
        verbose_name = "Product Information"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["name", "user", "brand", "size", "color"], name="unique_product_per_user"
            )
        ]

    def __str__(self):
        return "{}{}".format(self.name, self.unique_id)

    def get_absolute_url(self):
        return reverse("product-detail", kwargs={"slug": self.slug})

    def save(self, *args, **kwargs):
        if self.created_at is None:
            created_at = timezone.localtime(timezone.now())
        if self.unique_id is None:
            self.unique_id = str(uuid4()).split("-")[4]
            self.slug = slugify("{}{}".format(self.name, self.unique_id))
        self.slug = slugify("{}-{}".format(self.name, self.unique_id))
        # Every time we save, we will be recreating our slug and updated_at
        # This is a neat way to keep track of date created and date updated
        self.updated_at = timezone.localtime(timezone.now())

        super(Product, self).save(*args, **kwargs)


def generate_product_qr_token():
    return secrets.token_urlsafe(24)


class ProductQR(models.Model):
    """
    Immutable, versioned QR snapshot for a sales Product.
    Once generated, a QR token and its printed product details are never mutated.
    Creating a revised QR requires OTP verification and preserves all older QRs.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="qr_codes",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="product_qr_codes",
    )
    qr_token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        default=generate_product_qr_token,
    )
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    # Frozen product snapshot at QR generation time
    product_name = models.CharField(max_length=255)
    brand = models.CharField(max_length=100, null=True, blank=True)
    mrp = models.FloatField(null=True, blank=True)
    rate = models.FloatField(null=True, blank=True)
    size = models.CharField(max_length=60, null=True, blank=True)
    color = models.CharField(max_length=100, null=True, blank=True)
    net_weight = models.CharField(max_length=50, null=True, blank=True)
    ingredients = models.TextField(null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    where_to_buy = models.TextField(null=True, blank=True)
    extra_attributes = models.JSONField(default=dict, blank=True)
    batch_note = models.CharField(max_length=255, null=True, blank=True)

    # Frozen company / manufacturer snapshot at QR generation time
    company_name = models.CharField(max_length=255, null=True, blank=True)
    company_address = models.CharField(max_length=255, null=True, blank=True)
    company_phone = models.CharField(max_length=50, null=True, blank=True)
    company_email = models.EmailField(null=True, blank=True)
    company_pan = models.CharField(max_length=50, null=True, blank=True)
    company_registration_number = models.CharField(max_length=100, null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_product_qrs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = '"sales_data"."product_qr"'
        ordering = ("-version", "-created_at")
        constraints = [
            models.UniqueConstraint(
                fields=["product", "version"], name="unique_product_qr_version"
            )
        ]

    def __str__(self):
        return f"{self.product_name} QR v{self.version} ({self.qr_token[:8]})"


class Client(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="sales_clients",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="sales_client",
    )

    PROVINCES = [
        ("Province1", "Province1"),
        ("Province2", "Province2"),
        ("Province3", "Province3"),
    ]

    # Basic Fields
    client_name = models.CharField(max_length=255, null=False, blank=False)
    address_line_1 = models.CharField(max_length=200)
    address_line_2 = models.CharField(max_length=200, null=True, blank=True)
    # client_logo = models.ImageField(
    #     default="default_logo.jpg", upload_to="company_logos"
    # )
    province = models.CharField(choices=PROVINCES, blank=True, max_length=100)
    postal_code = models.CharField(null=True, blank=True, max_length=100)
    slug = models.SlugField(null=True, blank=True, max_length=10)
    contact_person = models.CharField(max_length=150, blank=True, null=True)
    contact_no = models.CharField(max_length=255, blank=True, null=True)
    alternate_phone = models.CharField(max_length=50, blank=True, null=True)
    email_address = models.CharField(
        null=True, blank=True, max_length=100
    )  # Fixed typo: "email_addrress" -> "email_address"
    website = models.CharField(max_length=255, blank=True, null=True)
    pan_number = models.CharField(max_length=255, blank=True, null=True)
    vat_number = models.CharField(max_length=255, blank=True, null=True)
    credit_limit = models.FloatField(null=True, blank=True)
    opening_balance = models.FloatField(default=0.0, null=True, blank=True)
    status = models.CharField(
        choices=(("Active", "Active"), ("Inactive", "Inactive")),
        max_length=255,
        null=True,
        blank=True,
    )
    PAYMENT_TERMS_CHOICES = [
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
        choices=PAYMENT_TERMS_CHOICES,
        default="7 Days",
        null=True,
        blank=True,
    )
    # Utility Fields
    unique_id = models.CharField(null=True, blank=True, max_length=200)
    remarks = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = True
        db_table = '"sales_data"."client"'
        verbose_name = "Sales Client Information"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["user", "client_name"],
                name="unique_sales_client_names",
            )
        ]

    def get_absolute_url(self):
        return reverse("client-detail", kwargs={"slug": self.slug})

    def get_session_encryption_key(self, request):
        """Get encryption key from session"""
        if not request.session.get("key_unlocked"):
            raise ValueError("Session not unlocked. Please provide password.")

        key_b64 = request.session.get("encryption_key")
        if not key_b64:
            raise ValueError("Encryption key not found in session")

        return base64.b64decode(key_b64)

    # def _encrypt_fields(self, key):
    #     """Encrypt sensitive fields individually"""
    #     pass
    #     if self.client_name:
    #         self.client_name = encrypt_text(self.client_name, key)
    #     if self.address_line_1:
    #         self.address_line_1 = encrypt_text(self.address_line_1, key)
    #     if self.province:
    #         self.province = encrypt_text(self.province, key)
    #     if self.postal_code:
    #         self.postal_code = encrypt_text(self.postal_code, key)
    #     if self.contact_number:
    #         self.contact_number = encrypt_text(self.contact_number, key)
    #     if self.email_address:
    #         self.email_address = encrypt_text(self.email_address, key)
    #     if self.pan_number:
    #         self.pan_number = encrypt_text(self.pan_number, key)
    #     if self.vat_number:
    #         self.vat_number = encrypt_text(self.vat_number, key)
    #     if self.remarks:
    #         self.remarks = encrypt_text(self.remarks, key)

    def save(self, *args, **kwargs):
        """
        Save method that uses session-stored encryption key
        Pass request object in kwargs to enable encryption
        """
        try:
            request = kwargs.pop("request", None)

            self.updated_at = timezone.localtime(timezone.now())

            if settings.ENABLE_ENCRYPTION and request:
                pass
                # actual_key = self.get_session_encryption_key(request)
                # self._encrypt_fields(actual_key)

            super().save(*args, **kwargs)
            print(f"Client saved successfully with ID: {self.pk}")

        except Exception as e:
            print(f"Error saving client: {e}")
            import traceback

            traceback.print_exc()
            raise

    # def decrypt_for_user(self, user, password=None, request=None):
    #     """
    #     Decrypt all encrypted fields for display/editing
    #     Can use either password or session-stored key
    #     """
    #     print("i am here at decrypt user client")

    #     try:
    #         if request and request.session.get("key_unlocked"):
    #             # Use session key
    #             actual_key = self.get_session_encryption_key(request)
    #         elif password:
    #             pass
    #             # Use password to unwrap key
    #             # key_record = UserEncryptionKey.objects.get(user=user)
    #             # actual_key = unwrap_key(
    #             #     key_record.wrapped_key, password, key_record.salt
    #             # )
    #         else:
    #             raise ValueError("Either password or unlocked session required")

    #         # Decrypt each field individually

    #         decrypted_data = decrypt_client_data(self, actual_key)

    #         # Add non-encrypted fields
    #         decrypted_data.update(
    #             {
    #                 "id": self.id,
    #                 # "client_logo": self.client_logo,
    #                 "slug": self.slug,
    #                 "status": self.status,
    #                 "unique_id": self.unique_id,
    #                 "created_at": self.created_at,
    #                 "updated_at": self.updated_at,
    #             }
    #         )

    #         return decrypted_data

    #     except Exception as e:
    #         raise ValueError(f"Decryption failed: {str(e)}")

    def __str__(self):
        return f"{self.unique_id}-{self.status}"


class Invoice(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="invoices",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="invoice",
    )
    fiscal_year = models.CharField(max_length=9, editable=False, blank=True)
    bs_date = models.CharField(max_length=100, null=True, blank=True)

    # MAIN MODEL , MASTER MODEL
    # who is the client and are the product that fit into it.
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
        "7 Days": datetime.timedelta(days=7),
        "14 Days": datetime.timedelta(days=14),
        "30 Days": datetime.timedelta(days=30),
        "45 Days": datetime.timedelta(days=45),
        "60 Days": datetime.timedelta(days=60),
        "70 Days": datetime.timedelta(days=70),
        "90 Days": datetime.timedelta(days=90),
    }

    STATUS = [
        ("OVERDUE", "OVERDUE"),
        ("PAID", "PAID"),
        ("PARTIALLY_PAID", "PARTIALLY_PAID"),
        ("DUE", ("DUE")),
    ]
    # Basic Field
    date = models.DateTimeField(null=True, blank=True)
    bill_number = models.IntegerField("Bill", null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    due_amount = models.FloatField(null=True, blank=True)
    remarks = models.CharField(max_length=255, blank=True, null=True)
    payment_terms = models.CharField(
        choices=TERMS, max_length=255, null=True, blank=True
    )
    invoice_status = models.CharField(
        choices=STATUS, max_length=255, null=True, blank=True
    )
    # payment_status = models.CharField(
    #     choices=STATUS, max_length=255, null=True, blank=True
    # )
    # Related Fields
    client = models.ForeignKey(
        Client,
        blank=True,
        null=True,
        on_delete=models.DO_NOTHING,
        related_name="invoice",
    )
    # DO_NOTHING: Does nothing in Django — relies on the DB, which raises IntegrityError.

    client_type = models.CharField(max_length=100, default="corporate")
    retailer_name = models.CharField(max_length=50, null=True, blank=True)
    email_address = models.CharField(max_length=100, null=True, blank=True)
    address_line_1 = models.CharField(max_length=255, null=True, blank=True)
    sub_total = models.FloatField(
        default=0.0,
        help_text="Sum of line-item totals before VAT.",
    )
    taxable_amount = models.FloatField(
        default=0.0,
        help_text="Sum of vatable line-item totals before VAT.",
    )
    non_taxable_amount = models.FloatField(
        default=0.0,
        help_text="Sum of non-vatable (PAN-only) line-item totals.",
    )
    vat_amount = models.FloatField(
        default=0.0,
        help_text="Total VAT amount applied to vatable products (0.00 for PAN-only / legacy invoices).",
    )
    is_vat_invoice = models.BooleanField(
        default=False,
        help_text="True when this invoice includes VAT on vatable products.",
    )
    total_amount = models.FloatField(null=False, blank=False)
    shipping_charge = models.FloatField(null=True, blank=True)
    delivered_by = models.CharField(
        max_length=20,
        choices=[("SELF", "Delivered by Self / User"), ("OTHER", "Delivered by Delivery Company / Other")],
        default="SELF",
        null=True,
        blank=True,
    )
    created_at = models.DateField(auto_now_add=True, blank=True, null=True)
    updated_at = models.DateField(auto_now=True, blank=True, null=True)

    @property
    def total_paid_amount(self):
        return self.payment.aggregate(total=Sum("amount_paid"))["total"] or 0

    def save(self, *args, **kwargs):
        import nepali_datetime
        if self.date:
            date_val = self.date
            if isinstance(date_val, str):
                from django.utils.dateparse import parse_datetime, parse_date
                parsed = parse_datetime(date_val) or parse_date(date_val)
                if parsed:
                    date_val = parsed
                    self.date = date_val
            try:
                if hasattr(date_val, 'date'):
                    self.bs_date = nepali_datetime.date.from_datetime_date(date_val.date())
                else:
                    self.bs_date = nepali_datetime.date.from_datetime_date(date_val)
            except Exception:
                pass

        if not self.fiscal_year:
            self.fiscal_year = get_nepal_fiscal_year_from_ad(self.date)
        if self.payment_terms:
            self.due_date = self.date + self.PAYMENT_TERMS[self.payment_terms]
        super().save(*args, **kwargs)

    class Meta:
        managed = True
        db_table = '"sales_data"."invoice"'
        verbose_name = "Invoice"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["bill_number", "user", "fiscal_year"],
                name="unique_bill_number_per_user",
            ),
        ]


class InvoiceProduct(models.Model):
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, null=True, blank=True
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True
    )
    product = models.ForeignKey(
        Product, blank=True, null=True, on_delete=models.DO_NOTHING
    )
    quantity = models.PositiveIntegerField()
    invoice = models.ForeignKey(
        "Invoice", on_delete=models.CASCADE, related_name="products"
    )
    rate = models.FloatField(null=False, blank=False)
    row_total = models.FloatField(null=False, blank=False)
    is_vatable = models.BooleanField(
        default=False,
        help_text="Snapshot of whether this line item was vatable when invoiced.",
    )
    vat_rate = models.FloatField(
        default=0.0,
        help_text="VAT percentage applied to this line item (e.g. 13.0 for Nepal VAT, 0.0 for PAN-only).",
    )
    vat_amount = models.FloatField(
        default=0.0,
        help_text="VAT amount for this line item (0.00 for non-vatable or legacy items).",
    )

    # PRODUCT QUANTITY PRICE INVOICE
    # BARLEY    10       90      1
    # MIXED     20       131.75  1
    # SUGARFR   20       131.75  1
    # CHANNA    18       127     1

    def get_row_total(self):
        return self.quantity * self.rate

    class Meta:
        db_table = '"sales_data"."invoice_product"'


class Payment(models.Model):
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="payment"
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
        db_table = '"sales_data"."payment"'
        verbose_name = "Payments"  # Human readable name for admin
        verbose_name_plural = "Inovices"
        ordering = ("-payment_date",)

        def __str__(self):
            return f"Payment of {self.amount_paid} on {self.payment_date} for Invoice{self.invoice.id}"

    TRANSACTION_TYPES = [
        ("CREDIT", "Credit"),
        ("DEBIT", "Debit"),
    ]


class CreditNote(models.Model):
    CREDIT_NOTE_STATUS = (
        ("issued", "Issued"),
        ("cancelled", "Cancelled"),
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="credit_notes",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="credit_note",
    )
    client = models.ForeignKey(Client, on_delete=models.DO_NOTHING)
    fiscal_year = models.CharField(max_length=9, editable=False, blank=True)
    credit_note_no = models.CharField(max_length=20, unique=True)
    date_issued = models.DateField(auto_now_add=True, null=True, blank=True)
    reason = models.TextField()
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=10,
        choices=CREDIT_NOTE_STATUS,
        default="issued",
        null=True,
        blank=True,
    )
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.SET_NULL,
        related_name="credit_note",
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.fiscal_year:
            ref_date = self.date_issued
            if not ref_date:
                ref_date = date.today()
            from datetime import datetime, time
            ref_datetime = datetime.combine(ref_date, time.min)
            self.fiscal_year = get_nepal_fiscal_year_from_ad(ref_datetime)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.credit_note_no

    class Meta:
        db_table = '"sales_data"."credit_note"'
        verbose_name = "Credit Note"
        ordering = ("-created_at",)


class CreditNoteProduct(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True
    )
    credit_note = models.ForeignKey(
        CreditNote, on_delete=models.CASCADE, related_name="credit_note_products"
    )
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="credit_note_products"
    )
    quantity = models.PositiveIntegerField()
    price = models.FloatField()
    row_total = models.FloatField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"sales_data"."credit_note_product"'
        verbose_name = "Credit Note Product"
        ordering = ("-created_at",)


class YtoClaim(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True
    )
    total_amount = models.FloatField()
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="yto_invoice"
    )
    client = models.ForeignKey(
        Client, on_delete=models.CASCADE, related_name="yto_client"
    )
    description = models.CharField(max_length=255, null=True, blank=True)
    fiscal_year = models.CharField(max_length=9, editable=False, blank=True)
    date_issued = models.DateField(auto_now_add=True, null=True, blank=True)

    class Meta:
        db_table = '"sales_data"."yto_claim"'
        verbose_name = "YTO Claim"


class Support(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True
    )
    total_amount = models.FloatField()
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="support_invoice"
    )
    client = models.ForeignKey(
        Client, on_delete=models.CASCADE, related_name="support_client"
    )
    description = models.CharField(max_length=255, null=True, blank=True)
    fiscal_year = models.CharField(max_length=9, editable=False, blank=True)
    date_issued = models.DateField(auto_now_add=True, null=True, blank=True)

    class Meta:
        db_table = '"sales_data"."support"'
        verbose_name = "Support Client"


# ---------------------------------------------------------------------------
# Warehouse & Stall QR Inventory Tracking System
# ---------------------------------------------------------------------------


def generate_stall_qr_token():
    return secrets.token_urlsafe(18)


class WarehouseStall(models.Model):
    """Physical stall / rack / bay / store shelf where manufactured or purchased products are stored."""

    LOCATION_TYPE_CHOICES = [
        ("WAREHOUSE", "Warehouse"),
        ("STORE", "Store / Showroom"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="warehouse_stalls",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="warehouse_stalls",
    )
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=40, blank=True, default="")
    zone = models.CharField(max_length=80, blank=True, default="")
    location_type = models.CharField(
        max_length=20, choices=LOCATION_TYPE_CHOICES, default="WAREHOUSE"
    )
    capacity = models.PositiveIntegerField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    qr_token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        default=generate_stall_qr_token,
    )
    qr_version = models.PositiveIntegerField(default=1)
    qr_generated_at = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"sales_data"."warehouse_stall"'
        ordering = ["location_type", "name"]
        verbose_name = "Warehouse Stall"

    def __str__(self):
        return f"{self.name} ({self.code or self.location_type})"


class InventoryStock(models.Model):
    """Live stock count of a product inside a specific warehouse/store stall."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="inventory_stocks",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="inventory_stocks",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="inventory_stocks",
    )
    stall = models.ForeignKey(
        WarehouseStall,
        on_delete=models.CASCADE,
        related_name="stocks",
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"sales_data"."inventory_stock"'
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "product", "stall"],
                name="unique_org_product_stall_stock",
            )
        ]
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.product.name} @ {self.stall.name}: {self.quantity}"


class InventoryMovement(models.Model):
    """Immutable QR scan / manual audit log of every stock IN, OUT, or TRANSFER event."""

    MOVEMENT_TYPE_CHOICES = [
        ("IN", "Stock In"),
        ("OUT", "Stock Out"),
        ("TRANSFER", "Transfer"),
    ]
    SOURCE_CHOICES = [
        ("QR_SCAN", "QR Scanner"),
        ("MANUAL", "Manual Entry"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inventory_movements",
    )
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="inventory_movements",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="inventory_movements",
    )
    stall = models.ForeignKey(
        WarehouseStall,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movements",
    )
    to_stall = models.ForeignKey(
        WarehouseStall,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incoming_transfers",
    )
    movement_type = models.CharField(max_length=16, choices=MOVEMENT_TYPE_CHOICES)
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=1)
    scanned_qr_code = models.CharField(max_length=200, blank=True, default="")
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="QR_SCAN")
    reference = models.CharField(max_length=120, blank=True, default="")
    remarks = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"sales_data"."inventory_movement"'
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.movement_type} {self.quantity} x {self.product.name}"
