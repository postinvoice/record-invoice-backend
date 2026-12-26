# Generated manually for Organization invoice template and company billing profile fields

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("account", "0036_add_waiter_role"),
    ]

    operations = [
        migrations.AddField(
            model_name="organization",
            name="invoice_template",
            field=models.CharField(
                choices=[
                    ("ird_classic", "IRD Classic Official"),
                    ("modern_slate", "Modern Corporate Slate"),
                    ("emerald_ledger", "Emerald Ledger"),
                    ("royal_indigo", "Royal Indigo"),
                    ("warm_amber", "Warm Trade Amber"),
                    ("minimal_mono", "Minimal Monochrome"),
                    ("crimson_executive", "Crimson Executive"),
                    ("compact_retail", "Compact Retail A4"),
                    ("sidebar_accent", "Left Accent Modern"),
                    ("heritage_bordered", "Heritage Framed"),
                ],
                default="ird_classic",
                max_length=50,
            ),
        ),
        migrations.AddField(
            model_name="organization",
            name="logo",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="organization",
            name="pan_number",
            field=models.CharField(blank=True, max_length=50, null=True),
        ),
        migrations.AddField(
            model_name="organization",
            name="vat_number",
            field=models.CharField(blank=True, max_length=50, null=True),
        ),
        migrations.AddField(
            model_name="organization",
            name="address",
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name="organization",
            name="phone",
            field=models.CharField(blank=True, max_length=50, null=True),
        ),
    ]
