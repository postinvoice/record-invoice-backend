# Data migration - populates purchase Category table with predefined categories

from django.db import migrations


PURCHASE_CATEGORIES = [
    # Grains & Agricultural Products
    {
        "name": "Wheat",
        "description": "Wheat and wheat-based raw materials",
    },
    {
        "name": "Maize",
        "description": "Maize (corn) and maize-based raw materials",
    },
    {
        "name": "Rice",
        "description": "Rice and rice-based raw materials",
    },
    {
        "name": "Barley",
        "description": "Barley grains and related products",
    },
    {
        "name": "Pulses & Lentils",
        "description": "Dal, lentils, beans and legumes",
    },
    {
        "name": "Other Grains",
        "description": "Other agricultural grain products",
    },

    # Clothing & Dress
    {
        "name": "Top",
        "description": "Tops, blouses, T-shirts and upper-body garments",
    },
    {
        "name": "One Piece",
        "description": "One-piece dresses and jumpsuits",
    },
    {
        "name": "Shirt",
        "description": "Formal and casual shirts for men and women",
    },
    {
        "name": "Pants & Trousers",
        "description": "Pants, trousers, jeans and lower-body garments",
    },
    {
        "name": "Saree",
        "description": "Sarees and traditional draped clothing",
    },
    {
        "name": "Kurta & Salwar",
        "description": "Kurta, salwar kameez and ethnic wear",
    },
    {
        "name": "Jacket & Coat",
        "description": "Jackets, coats and outerwear",
    },
    {
        "name": "Skirt",
        "description": "Skirts of all styles and lengths",
    },
    {
        "name": "Undergarments",
        "description": "Innerwear and undergarments",
    },
    {
        "name": "Accessories",
        "description": "Belts, scarves, hats, socks and clothing accessories",
    },
    {
        "name": "Other Clothing",
        "description": "Other miscellaneous clothing and dress items",
    },

    # General
    {
        "name": "Other",
        "description": "Miscellaneous items not covered by other categories",
    },
]


def populate_categories(apps, schema_editor):
    Category = apps.get_model("purchase", "Category")
    db_alias = schema_editor.connection.alias
    for cat in PURCHASE_CATEGORIES:
        Category.objects.using(db_alias).get_or_create(
            name=cat["name"],
            defaults={"description": cat["description"]},
        )


def reverse_populate_categories(apps, schema_editor):
    Category = apps.get_model("purchase", "Category")
    db_alias = schema_editor.connection.alias
    names = [cat["name"] for cat in PURCHASE_CATEGORIES]
    Category.objects.using(db_alias).filter(name__in=names).delete()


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
