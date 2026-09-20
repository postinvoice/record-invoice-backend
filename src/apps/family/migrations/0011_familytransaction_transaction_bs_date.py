from django.db import migrations, models


def populate_bs_dates(apps, schema_editor):
    FamilyTransaction = apps.get_model("family", "FamilyTransaction")
    import nepali_datetime

    for tx in FamilyTransaction.objects.filter(transaction_date__isnull=False):
        try:
            date_val = tx.transaction_date
            if hasattr(date_val, "date"):
                date_val = date_val.date()
            tx.transaction_bs_date = str(
                nepali_datetime.date.from_datetime_date(date_val)
            )
            tx.save(update_fields=["transaction_bs_date"])
        except Exception:
            pass


class Migration(migrations.Migration):

    dependencies = [
        ("family", "0010_populate_personal_expenses"),
    ]

    operations = [
        migrations.AddField(
            model_name="familytransaction",
            name="transaction_bs_date",
            field=models.CharField(blank=True, max_length=100, null=True),
        ),
        migrations.RunPython(populate_bs_dates, reverse_code=migrations.RunPython.noop),
    ]
