from django.db import migrations


def populate_clothing_categories(apps, schema_editor):
    pass


def reverse_populate_clothing_categories(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("purchase", "0004_category_add_type"),
    ]

    operations = [
        migrations.RunPython(
            populate_clothing_categories,
            reverse_code=reverse_populate_clothing_categories,
        ),
    ]
