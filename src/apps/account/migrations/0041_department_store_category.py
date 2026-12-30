from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0040_organization_currency"),
    ]

    operations = [
        migrations.AlterField(
            model_name="organization",
            name="business_category",
            field=models.CharField(
                blank=True,
                choices=[
                    ("Manufacturing / Production", "Manufacturing / Production"),
                    ("Department Store", "Department Store"),
                    ("Wholesale / Distribution", "Wholesale / Distribution"),
                    ("Restaurant / Cafe", "Restaurant / Cafe"),
                    ("Hotel / Lodge", "Hotel / Lodge"),
                    ("Bakery / Sweets", "Bakery / Sweets"),
                    ("Bar / Lounge", "Bar / Lounge"),
                    ("Food", "Food"),
                    ("Clothing", "Clothing"),
                    ("Food/Grains", "Food / Grains"),
                    ("Clothing/Dress", "Clothing / Dress"),
                    ("Electronics / Gadgets", "Electronics / Gadgets"),
                    ("Cosmetics / Pharmacy", "Cosmetics / Pharmacy"),
                    ("General Retail", "General Retail"),
                    ("Services", "Services"),
                    ("Other", "Other"),
                ],
                max_length=50,
                null=True,
            ),
        ),
        migrations.AlterField(
            model_name="user",
            name="business_category",
            field=models.CharField(
                blank=True,
                choices=[
                    ("Manufacturing / Production", "Manufacturing / Production"),
                    ("Department Store", "Department Store"),
                    ("Wholesale / Distribution", "Wholesale / Distribution"),
                    ("Restaurant / Cafe", "Restaurant / Cafe"),
                    ("Hotel / Lodge", "Hotel / Lodge"),
                    ("Bakery / Sweets", "Bakery / Sweets"),
                    ("Bar / Lounge", "Bar / Lounge"),
                    ("Food", "Food"),
                    ("Clothing", "Clothing"),
                    ("Food/Grains", "Food / Grains"),
                    ("Clothing/Dress", "Clothing / Dress"),
                    ("Electronics / Gadgets", "Electronics / Gadgets"),
                    ("Cosmetics / Pharmacy", "Cosmetics / Pharmacy"),
                    ("General Retail", "General Retail"),
                    ("Services", "Services"),
                    ("Other", "Other"),
                ],
                max_length=50,
                null=True,
            ),
        ),
    ]
