# Migration - adds category_type field to expense Category and updates seeded rows

from django.db import migrations, models

# Maps category name -> type, matching the data seeded in 0003_add_default_categories
EXPENSE_CATEGORY_TYPE_MAP = {
    # Business
    "Rent": "Business",
    "Utilities": "Business",
    "Transportation": "Business",
    "Salaries & Wages": "Business",
    "Office Supplies": "Business",
    "Maintenance": "Business",
    "Marketing": "Business",
    "Software": "Business",
    "Manufacturing": "Business",
    "Load/Unload": "Business",
    "Paper Products & Filing": "Business",
    # Personal
    "Food & Beverages": "Personal",
    "Groceries": "Personal",
    "Dining Out": "Personal",
    "Health & Medical": "Personal",
    "Education": "Personal",
    "Bills & Payments": "Personal",
    "Savings & Investment": "Personal",
    "Loans & EMI": "Personal",
    "Insurance": "Personal",
    # Household
    "Household Items": "Household",
    "Home Decor": "Household",
    "Appliances": "Household",
    # Lifestyle
    "Clothing": "Lifestyle",
    "Footwear": "Lifestyle",
    "Personal Care": "Lifestyle",
    "Beauty & Skincare": "Lifestyle",
    "Gym & Fitness": "Lifestyle",
    "Sports": "Lifestyle",
    "Entertainment": "Lifestyle",
    "Travel": "Lifestyle",
    # Kids
    "Kids Expenses": "Kids",
    "Childcare": "Kids",
    # General
    "Accessories": "General",
    "Salon & Grooming": "General",
    "Gifts & Donations": "General",
    "Miscellaneous": "General",
}


def assign_expense_category_types(apps, schema_editor):
    Category = apps.get_model("expense", "Category")
    db_alias = schema_editor.connection.alias
    for name, cat_type in EXPENSE_CATEGORY_TYPE_MAP.items():
        Category.objects.using(db_alias).filter(name=name).update(
            category_type=cat_type
        )


def reverse_assign_expense_category_types(apps, schema_editor):
    Category = apps.get_model("expense", "Category")
    db_alias = schema_editor.connection.alias
    Category.objects.using(db_alias).update(category_type=None)


class Migration(migrations.Migration):

    dependencies = [
        ("expense", "0005_remove_expense_unique_expense_in_a_day_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="category_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("Business", "Business"),
                    ("Personal", "Personal"),
                    ("Household", "Household"),
                    ("Lifestyle", "Lifestyle"),
                    ("Kids", "Kids"),
                    ("General", "General"),
                ],
                max_length=50,
                null=True,
            ),
        ),
        migrations.RunPython(
            assign_expense_category_types,
            reverse_code=reverse_assign_expense_category_types,
        ),
    ]
