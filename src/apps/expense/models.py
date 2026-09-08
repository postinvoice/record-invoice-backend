from django.db import models
from django.conf import settings


# Create your models here.
class Category(models.Model):
    CATEGORY_TYPES = [
        ("Business", "Business"),
        ("Personal", "Personal"),
        ("Household", "Household"),
        ("Lifestyle", "Lifestyle"),
        ("Kids", "Kids"),
        ("General", "General"),
    ]

    name = models.CharField(max_length=200, null=False, blank=False)
    description = models.TextField()
    category_type = models.CharField(
        max_length=50, choices=CATEGORY_TYPES, null=True, blank=True
    )

    class Meta:
        db_table = '"expense_data"."category"'

    def __str__(self):
        return self.name


class Expense(models.Model):
    organization = models.ForeignKey(
        "account.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="expenses",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        related_name="expense",
    )

    date = models.DateTimeField()
    category = models.ForeignKey("Category", on_delete=models.DO_NOTHING)
    name = models.CharField(max_length=200, null=False, blank=False)
    price = models.FloatField()

    title = models.TextField(null=True, blank=True)
    remarks = models.TextField(null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    shipping_charge = models.TextField(null=True, blank=True)
    total_amount = models.FloatField()
    bs_date = models.CharField(max_length=50, null=True, blank=True)
    # null=True → allows the database column to store NULL (important for existing rows).
    # blank=True → allows Django forms and admin to leave this field empty (form-level validation).

    class Meta:
        db_table = '"expense_data"."expense"'
        constraints = [
            models.UniqueConstraint(
                fields=["user", "name", "price", "date"],
                name="unique_expense_in_a_day",
            )
        ]

    def save(self, *args, **kwargs):
        if self.price is not None:
            self.total_amount = self.price
        elif self.total_amount is not None:
            self.price = self.total_amount
            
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
            
        super().save(*args, **kwargs)
