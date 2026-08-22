from django.db import models
from django.conf import settings


class Party(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="finance_party",
    )
    port = models.ForeignKey(
        "account.UserPortfolio",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="finance_parties",
    )
    name = models.CharField(max_length=255)
    is_customer = models.BooleanField(default=False)
    is_supplier = models.BooleanField(default=False)
    is_bank = models.BooleanField(default=False)
    # contact info
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)

    class Meta:
        db_table = '"finance_data"."party"'
        constraints = [
            models.UniqueConstraint(
                fields=["name", "email", "phone", "address", "port"],
                name="unique_party",
            )
        ]


class Liability(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="finance_liability",
    )
    port = models.ForeignKey(
        "account.UserPortfolio",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="finance_liabilities",
    )
    name = models.CharField(max_length=255)
    liability_type = models.CharField(
        max_length=50,
        choices=[
            ("loan", "Loan"),
            ("payable", "Accounts Payable"),
            ("tax", "Tax Payable"),
            ("other", "Other"),
        ],
    )

    party = models.ForeignKey(
        Party,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    interest_rate = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=20,
        choices=[
            ("active", "Active"),
            ("closed", "Closed"),
        ],
        default="active",
    )

    description = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def outstanding_amount(self):
        return self.total_amount - self.paid_amount

    class Meta:
        db_table = '"finance_data"."liability"'


class LiabilityPayment(models.Model):
    liability = models.ForeignKey(Liability, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField()
    payment_method = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"finance_data"."liability_payment"'
