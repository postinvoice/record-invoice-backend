import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("account", "0013_rename_userportfolio_to_organization"),
        ("purchase", "0011_alter_product_port_alter_purchaseorder_port_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="payment",
            name="port",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                to="account.organization",
            ),
        ),
    ]
