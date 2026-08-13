# Data migration - adds 'Food & Beverages' and 'Paper Products & Filing' to expense Category table

from django.db import migrations

NEW_CATEGORIES = [
    {
        "name": "Food & Beverages",
        "description": "Food, drinks, dining, and beverage expenses",
        "category_type": "Personal",
    },
    {
        "name": "Paper Products & Filing",
        "description": "Paper products, files, folders, notebooks, and filing supplies",
        "category_type": "Business",
    },
]


def add_new_categories(apps, schema_editor):
    Category = apps.get_model("expense", "Category")
    db_alias = schema_editor.connection.alias
    for cat in NEW_CATEGORIES:
        Category.objects.using(db_alias).get_or_create(
            name=cat["name"],
            defaults={
                "description": cat["description"],
                "category_type": cat["category_type"],
            },
        )


def remove_new_categories(apps, schema_editor):
    Category = apps.get_model("expense", "Category")
    db_alias = schema_editor.connection.alias
    names = [cat["name"] for cat in NEW_CATEGORIES]
    Category.objects.using(db_alias).filter(name__in=names).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("expense", "0006_category_add_type"),
    ]

    operations = [
        migrations.RunPython(
            add_new_categories,
            reverse_code=remove_new_categories,
        ),
    ]
