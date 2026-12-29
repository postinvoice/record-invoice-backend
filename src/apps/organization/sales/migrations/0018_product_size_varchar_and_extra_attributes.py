# Generated manually to widen Product.size/brand and add extra_attributes JSONField

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0017_product_mrp_and_productqr"),
    ]

    operations = [
        migrations.AlterField(
            model_name="product",
            name="brand",
            field=models.CharField(blank=True, max_length=100, null=True),
        ),
        migrations.AlterField(
            model_name="product",
            name="size",
            field=models.CharField(blank=True, max_length=60, null=True),
        ),
        migrations.AddField(
            model_name="product",
            name="extra_attributes",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Category-specific product attributes (e.g. fabric, battery, warranty, allergens).",
            ),
        ),
        migrations.AlterField(
            model_name="productqr",
            name="size",
            field=models.CharField(blank=True, max_length=60, null=True),
        ),
        migrations.AddField(
            model_name="productqr",
            name="extra_attributes",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
