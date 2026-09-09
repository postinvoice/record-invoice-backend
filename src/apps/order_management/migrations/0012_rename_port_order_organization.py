import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0017_rename_port_draft_organization_and_more'),
        ('order_management', '0011_alter_order_port'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql='ALTER TABLE IF EXISTS "order_data"."order" RENAME COLUMN "port_id" TO "organization_id";',
                    reverse_sql='ALTER TABLE IF EXISTS "order_data"."order" RENAME COLUMN "organization_id" TO "port_id";',
                ),
            ],
            state_operations=[
                migrations.RenameField(
                    model_name='order',
                    old_name='port',
                    new_name='organization',
                ),
                migrations.AlterField(
                    model_name='order',
                    name='organization',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='order_management_orders', to='account.Organization'),
                ),
            ],
        ),
    ]
