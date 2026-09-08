import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0013_rename_userportfolio_to_organization'),
        ('expense', '0010_alter_expense_port'),
        ('finance', '0005_alter_liability_port_alter_party_port'),
        ('order_management', '0011_alter_order_port'),
        ('purchase', '0011_alter_product_port_alter_purchaseorder_port_and_more'),
        ('sales', '0011_userportfolio_email'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.AlterField(
                    model_name='client',
                    name='port',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='sales_client_port', to='account.organization'),
                ),
                migrations.AlterField(
                    model_name='invoice',
                    name='port',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='account.organization'),
                ),
                migrations.AlterField(
                    model_name='product',
                    name='port',
                    field=models.ForeignKey(blank=True, help_text='user organization id', null=True, on_delete=django.db.models.deletion.CASCADE, to='account.organization'),
                ),
                migrations.AlterField(
                    model_name='creditnote',
                    name='port',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='credit_note_port', to='account.organization'),
                ),
                migrations.AlterField(
                    model_name='invoiceproduct',
                    name='port',
                    field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='account.organization'),
                ),
                migrations.DeleteModel(
                    name='UserPortfolio',
                ),
            ]
        )
    ]
