# Migration - no-op for category_type

from django.db import migrations


def assign_category_types(apps, schema_editor):
    pass


def reverse_assign_category_types(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("purchase", "0003_populate_purchase_categories"),
    ]

    operations = [
        migrations.RunPython(
            assign_category_types,
            reverse_code=reverse_assign_category_types,
        ),
    ]
