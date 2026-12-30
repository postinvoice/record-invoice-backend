import secrets
from django.db import migrations, models
import django.utils.timezone
import apps.organization.sales.models


def backfill_existing_stall_qrs(apps, schema_editor):
    WarehouseStall = apps.get_model("sales", "WarehouseStall")
    now = django.utils.timezone.now()
    existing_tokens = set(
        WarehouseStall.objects.exclude(qr_token__isnull=True)
        .exclude(qr_token="")
        .values_list("qr_token", flat=True)
    )
    for stall in WarehouseStall.objects.all():
        updated_fields = []
        if not stall.qr_token:
            token = secrets.token_urlsafe(18)
            while token in existing_tokens:
                token = secrets.token_urlsafe(18)
            existing_tokens.add(token)
            stall.qr_token = token
            updated_fields.append("qr_token")
        if not stall.qr_version:
            stall.qr_version = 1
            updated_fields.append("qr_version")
        if not stall.qr_generated_at:
            stall.qr_generated_at = stall.created_at or now
            updated_fields.append("qr_generated_at")
        if updated_fields:
            stall.save(update_fields=updated_fields)


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0021_product_purchase_rate"),
    ]

    operations = [
        migrations.AddField(
            model_name="warehousestall",
            name="qr_token",
            field=models.CharField(blank=True, db_index=True, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="warehousestall",
            name="qr_version",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="warehousestall",
            name="qr_generated_at",
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
        migrations.RunPython(backfill_existing_stall_qrs, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="warehousestall",
            name="qr_token",
            field=models.CharField(
                db_index=True,
                default=apps.organization.sales.models.generate_stall_qr_token,
                max_length=64,
                unique=True,
            ),
        ),
    ]
