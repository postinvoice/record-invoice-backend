# Migration - adds category_type field to purchase Category

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("purchase", "0003_populate_purchase_categories"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="category_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("Food", "Food / Grains"),
                    ("Clothing", "Clothing / Dress"),
                    ("Other", "Other"),
                ],
                max_length=50,
                null=True,
            ),
        ),
    ]
