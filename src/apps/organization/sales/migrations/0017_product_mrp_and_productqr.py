# Generated manually for Product MRP/customer fields and immutable ProductQR model

import apps.organization.sales.models
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0038_organization_registration_number"),
        ("sales", "0016_invoice_is_vat_invoice_invoice_non_taxable_amount_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="mrp",
            field=models.FloatField(
                blank=True,
                help_text="Maximum Retail Price (MRP) displayed to customers.",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="net_weight",
            field=models.CharField(
                blank=True,
                help_text="Net weight or volume (e.g. 500g, 1L).",
                max_length=50,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="ingredients",
            field=models.TextField(
                blank=True,
                help_text="Ingredients, materials, or composition for customer label.",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="description",
            field=models.TextField(
                blank=True,
                help_text="Customer-facing description explaining what the product is.",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="where_to_buy",
            field=models.TextField(
                blank=True,
                help_text="Where customers can purchase this product (outlets, stores, website).",
                null=True,
            ),
        ),
        migrations.CreateModel(
            name="ProductQR",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "qr_token",
                    models.CharField(
                        db_index=True,
                        default=apps.organization.sales.models.generate_product_qr_token,
                        max_length=64,
                        unique=True,
                    ),
                ),
                ("version", models.PositiveIntegerField(default=1)),
                ("is_active", models.BooleanField(default=True)),
                ("product_name", models.CharField(max_length=255)),
                ("brand", models.CharField(blank=True, max_length=100, null=True)),
                ("mrp", models.FloatField(blank=True, null=True)),
                ("rate", models.FloatField(blank=True, null=True)),
                ("size", models.CharField(blank=True, max_length=50, null=True)),
                ("color", models.CharField(blank=True, max_length=100, null=True)),
                ("net_weight", models.CharField(blank=True, max_length=50, null=True)),
                ("ingredients", models.TextField(blank=True, null=True)),
                ("description", models.TextField(blank=True, null=True)),
                ("where_to_buy", models.TextField(blank=True, null=True)),
                ("batch_note", models.CharField(blank=True, max_length=255, null=True)),
                ("company_name", models.CharField(blank=True, max_length=255, null=True)),
                ("company_address", models.CharField(blank=True, max_length=255, null=True)),
                ("company_phone", models.CharField(blank=True, max_length=50, null=True)),
                ("company_email", models.EmailField(blank=True, max_length=254, null=True)),
                ("company_pan", models.CharField(blank=True, max_length=50, null=True)),
                (
                    "company_registration_number",
                    models.CharField(blank=True, max_length=100, null=True),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="created_product_qrs",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "organization",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="product_qr_codes",
                        to="account.organization",
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="qr_codes",
                        to="sales.product",
                    ),
                ),
            ],
            options={
                "db_table": '"sales_data"."product_qr"',
                "ordering": ("-version", "-created_at"),
                "managed": True,
            },
        ),
        migrations.AddConstraint(
            model_name="productqr",
            constraint=models.UniqueConstraint(
                fields=("product", "version"), name="unique_product_qr_version"
            ),
        ),
    ]
