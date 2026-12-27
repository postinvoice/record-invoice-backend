from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0037_organization_invoice_template_and_profile"),
    ]

    operations = [
        migrations.AddField(
            model_name="organization",
            name="registration_number",
            field=models.CharField(blank=True, max_length=100, null=True),
        ),
    ]
