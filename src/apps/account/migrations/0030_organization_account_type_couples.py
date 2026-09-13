from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0029_organization_account_type_friend"),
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
                    ("COUPLES", "Couples"),
                ],
                default="BUSINESS",
                max_length=20,
            ),
        ),
    ]
