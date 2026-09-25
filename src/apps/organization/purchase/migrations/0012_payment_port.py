import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("purchase", "0011_alter_product_port_alter_purchaseorder_port_and_more"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql='ALTER TABLE "purchase_data"."payment" ADD COLUMN IF NOT EXISTS "port_id" bigint NULL;',
                    reverse_sql=""
                )
            ],
            state_operations=[
                migrations.AddField(
                    model_name="payment",
                    name="port",
                    field=models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        to="account.UserPortfolio",
                    ),
                ),
            ]
        )
    ]
