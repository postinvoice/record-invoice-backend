# Generated manually for FamilyTransaction paid_by field

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('family', '0008_kalimatipricehistory'),
    ]

    operations = [
        migrations.AddField(
            model_name='familytransaction',
            name='paid_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='paid_transactions',
                to='family.familymember',
            ),
        ),
    ]
