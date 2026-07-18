# Migration - adds category_type field to purchase Category and updates seeded rows

from django.db import migrations, models

# Maps category name -> type, matching the data seeded in 0003
CATEGORY_TYPE_MAP = {
    # Food / Grains
    "Wheat": "Food",
    "Maize": "Food",
    "Rice": "Food",
    "Barley": "Food",
    "Pulses & Lentils": "Food",
    "Other Grains": "Food",
    # Clothing / Dress
    "Top": "Clothing",
    "One Piece": "Clothing",
    "Shirt": "Clothing",
    "Pants & Trousers": "Clothing",
    "Saree": "Clothing",
    "Kurta & Salwar": "Clothing",
    "Jacket & Coat": "Clothing",
    "Skirt": "Clothing",
    "Undergarments": "Clothing",
    "Accessories": "Clothing",
    "Other Clothing": "Clothing",
    # Other
    "Other": "Other",
}


def assign_category_types(apps, schema_editor):
    Category = apps.get_model("purchase", "Category")
    db_alias = schema_editor.connection.alias
    for name, cat_type in CATEGORY_TYPE_MAP.items():
        Category.objects.using(db_alias).filter(name=name).update(
            category_type=cat_type
        )


def reverse_assign_category_types(apps, schema_editor):
    Category = apps.get_model("purchase", "Category")
    db_alias = schema_editor.connection.alias
    Category.objects.using(db_alias).update(category_type=None)


class Migration(migrations.Migration):

    dependencies = [
        ("purchase", "0003_populate_purchase_categories"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="category_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("Food", "Food / Grains"),
                    ("Clothing", "Clothing / Dress"),
                    ("Other", "Other"),
                ],
                max_length=50,
                null=True,
            ),
        ),
        migrations.RunPython(
            assign_category_types,
            reverse_code=reverse_assign_category_types,
        ),
    ]
