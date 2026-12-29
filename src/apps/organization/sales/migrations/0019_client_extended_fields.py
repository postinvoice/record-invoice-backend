# Generated manually to add extended client detail fields

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0018_product_size_varchar_and_extra_attributes"),
    ]

    operations = [
        migrations.AddField(
            model_name="client",
            name="address_line_2",
            field=models.CharField(blank=True, max_length=200, null=True),
        ),
        migrations.AddField(
            model_name="client",
            name="contact_person",
            field=models.CharField(blank=True, max_length=150, null=True),
        ),
        migrations.AddField(
            model_name="client",
            name="alternate_phone",
            field=models.CharField(blank=True, max_length=50, null=True),
        ),
        migrations.AddField(
            model_name="client",
            name="website",
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name="client",
            name="credit_limit",
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="client",
            name="opening_balance",
            field=models.FloatField(blank=True, default=0.0, null=True),
        ),
    ]
