from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('family', '0020_familyincome_email_familyincome_user_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='familyinvestment',
            name='deduct_from_salary',
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name='familyinvestment',
            name='current_value',
            field=models.DecimalField(blank=True, decimal_places=2, default=0, max_digits=15, null=True),
        ),
    ]
