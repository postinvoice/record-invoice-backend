# Migration - adds business_category field to the User model

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="business_category",
            field=models.CharField(
                blank=True,
                choices=[
                    ("Food/Grains", "Food / Grains"),
                    ("Clothing/Dress", "Clothing / Dress"),
                    ("General Retail", "General Retail"),
                    ("Services", "Services"),
                    ("Other", "Other"),
                ],
                max_length=50,
                null=True,
            ),
        ),
    ]
