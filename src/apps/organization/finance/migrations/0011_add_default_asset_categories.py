from decimal import Decimal
from django.db import migrations


def create_default_asset_categories(apps, schema_editor):
    try:
        Organization = apps.get_model("account", "Organization")
    except LookupError:
        Organization = apps.get_model("account", "UserPortfolio")

    AssetCategory = apps.get_model("finance", "AssetCategory")

    default_categories = [
        {
            "name": "Computers & IT Equipment",
            "code": "IT-COMP",
            "description": "Computers, laptops, servers, networking, and IT infrastructure.",
            "color": "#1E88E5",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 3,
            "default_depreciation_rate": Decimal("33.3333"),
        },
        {
            "name": "Office Furniture & Fixtures",
            "code": "FURN-FIX",
            "description": "Desks, chairs, tables, cabinets, and office fixtures.",
            "color": "#8E24AA",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 5,
            "default_depreciation_rate": Decimal("20.0000"),
        },
        {
            "name": "Vehicles & Automobiles",
            "code": "VEHICLES",
            "description": "Motor vehicles, delivery vans, motorbikes, and trucks.",
            "color": "#FB8C00",
            "depreciation_method": "reducing_balance",
            "default_useful_life_years": 5,
            "default_depreciation_rate": Decimal("20.0000"),
        },
        {
            "name": "Machinery & Heavy Equipment",
            "code": "MACH-EQP",
            "description": "Industrial machinery, plant equipment, generators, and tools.",
            "color": "#43A047",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 7,
            "default_depreciation_rate": Decimal("14.2857"),
        },
        {
            "name": "Buildings & Real Estate",
            "code": "BUILDING",
            "description": "Office buildings, warehouses, factories, and real estate properties.",
            "color": "#6D4C41",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 20,
            "default_depreciation_rate": Decimal("5.0000"),
        },
        {
            "name": "Other Fixed Assets",
            "code": "OTHER",
            "description": "General fixed assets and miscellaneous capital property.",
            "color": "#757575",
            "depreciation_method": "straight_line",
            "default_useful_life_years": 5,
            "default_depreciation_rate": Decimal("20.0000"),
        },
    ]

    # Create system default categories (where org=None, user=None)
    for cat in default_categories:
        AssetCategory.objects.get_or_create(
            organization=None,
            user=None,
            name=cat["name"],
            defaults=cat,
        )

    # Seed for all existing organizations
    for org in Organization.objects.all():
        for cat in default_categories:
            AssetCategory.objects.get_or_create(
                organization=org,
                name=cat["name"],
                defaults=cat,
            )


def reverse_default_asset_categories(apps, schema_editor):
    AssetCategory = apps.get_model("finance", "AssetCategory")
    FixedAsset = apps.get_model("finance", "FixedAsset")
    default_names = [
        "Computers & IT Equipment",
        "Office Furniture & Fixtures",
        "Vehicles & Automobiles",
        "Machinery & Heavy Equipment",
        "Buildings & Real Estate",
        "Other Fixed Assets",
    ]
    for cat in AssetCategory.objects.filter(name__in=default_names):
        if not FixedAsset.objects.filter(category=cat).exists():
            cat.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0010_alter_assetcategory_user"),
    ]

    operations = [
        migrations.RunPython(
            create_default_asset_categories, reverse_default_asset_categories
        ),
    ]
