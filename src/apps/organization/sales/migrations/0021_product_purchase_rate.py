from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0020_warehouse_stall_inventory"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="purchase_rate",
            field=models.FloatField(
                blank=True,
                default=0.0,
                help_text="Default purchase / cost price per unit (used in Department Store unified catalog).",
                null=True,
            ),
        ),
    ]
