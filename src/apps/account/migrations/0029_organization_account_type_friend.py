from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0028_organization_account_type"),
    ]

    operations = [
        migrations.AlterField(
            model_name="organization",
            name="account_type",
            field=models.CharField(
                choices=[
                    ("BUSINESS", "Business"),
                    ("FAMILY", "Family"),
                    ("FRIEND", "Friend"),
                ],
                default="BUSINESS",
                max_length=20,
            ),
        ),
    ]
