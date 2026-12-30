from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0011_add_default_asset_categories"),
    ]

    operations = [
        migrations.AddField(
            model_name="fixedasset",
            name="is_vatable",
            field=models.BooleanField(
                default=False,
                help_text="Whether this fixed asset is vatable",
            ),
        ),
        migrations.AddField(
            model_name="fixedasset",
            name="vat_rate",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("13.00"),
                help_text="VAT rate % (default 13% in Nepal)",
                max_digits=5,
            ),
        ),
        migrations.AddField(
            model_name="fixedasset",
            name="vat_amount",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0.00"),
                help_text="VAT amount paid on acquisition",
                max_digits=15,
            ),
        ),
    ]
