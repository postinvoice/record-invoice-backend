# Data migration - populates purchase Category table with 5 predefined categories

from django.db import migrations

PURCHASE_CATEGORIES = [
    {
        "id": 1,
        "name": "Apparel & Clothing",
        "description": "Apparel, dress and clothing products",
    },
    {
        "id": 2,
        "name": "Food & Beverages",
        "description": "Food items, grains and beverages",
    },
    {
        "id": 3,
        "name": "Electronics & Tech",
        "description": "Electronics, gadgets and tech products",
    },
    {
        "id": 4,
        "name": "Furniture & Home",
        "description": "Furniture and home improvement items",
    },
    {
        "id": 5,
        "name": "Health & Personal Care",
        "description": "Health, wellness and personal care items",
    },
]


def populate_categories(apps, schema_editor):
    Category = apps.get_model("purchase", "Category")
    db_alias = schema_editor.connection.alias
    for cat in PURCHASE_CATEGORIES:
        Category.objects.using(db_alias).update_or_create(
            id=cat["id"],
            defaults={
                "name": cat["name"],
                "description": cat["description"],
            },
        )


def reverse_populate_categories(apps, schema_editor):
    Category = apps.get_model("purchase", "Category")
    db_alias = schema_editor.connection.alias
    ids = [cat["id"] for cat in PURCHASE_CATEGORIES]
    Category.objects.using(db_alias).filter(id__in=ids).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("purchase", "0002_category_add_description"),
    ]

    operations = [
        migrations.RunPython(
            populate_categories,
            reverse_code=reverse_populate_categories,
        ),
    ]
