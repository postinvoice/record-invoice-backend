# Migration - removes category_type column from purchase Category table

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("purchase", "0007_rename_contact_number_supplier_contact_no_and_more"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="category",
            name="category_type",
        ),
    ]
