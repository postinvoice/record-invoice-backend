# Generated manually to add currency field to Organization

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0039_organization_business_category_choices"),
    ]

    operations = [
        migrations.AddField(
            model_name="organization",
            name="currency",
            field=models.CharField(blank=True, default="NPR", max_length=10, null=True),
        ),
    ]
