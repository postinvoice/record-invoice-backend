from django.db import migrations


def default_category(apps, schema_editor):
    ExpenseCategory = apps.get_model("expense", "Category")

    static_categories = [
        # Business
        {
            "name": "Rent",
            "description": "Office, warehouse, or shop rent",
            "expense_type": "Business",
        },
        {
            "name": "Utilities",
            "description": "Electricity, water, internet, etc.",
            "expense_type": "Business",
        },
        {
            "name": "Transportation",
            "description": "Fuel, logistics, delivery",
            "expense_type": "Business",
        },
        {
            "name": "Salaries & Wages",
            "description": "Employee payments",
            "expense_type": "Business",
        },
        {
            "name": "Office Supplies",
            "description": "Stationery, cleaning, etc.",
            "expense_type": "Business",
        },
        {
            "name": "Maintenance",
            "description": "Repairs and servicing",
            "expense_type": "Business",
        },
        {
            "name": "Marketing",
            "description": "Ads, branding, promotions",
            "expense_type": "Business",
        },
        {
            "name": "Software",
            "description": "Licenses, SaaS subscriptions",
            "expense_type": "Business",
        },
        {
            "name": "Manufacturing",
            "description": "Production-related costs",
            "expense_type": "Business",
        },
        {
            "name": "Load/Unload",
            "description": "Material handling costs",
            "expense_type": "Business",
        },
        {
            "name": "Paper Products & Filing",
            "description": "Paper products, files, folders, notebooks, and filing supplies",
            "expense_type": "Business",
        },
        # Personal (General)
        {
            "name": "Food & Beverages",
            "description": "Food, drinks, dining, and beverage expenses",
            "expense_type": "Personal",
        },
        {
            "name": "Groceries",
            "description": "Daily food and essentials",
            "expense_type": "Personal",
        },
        {
            "name": "Dining Out",
            "description": "Restaurants, cafes",
            "expense_type": "Personal",
        },
        {
            "name": "Health & Medical",
            "description": "Doctor, medicines",
            "expense_type": "Personal",
        },
        {
            "name": "Education",
            "description": "Fees, books, courses",
            "expense_type": "Personal",
        },
        {
            "name": "Bills & Payments",
            "description": "Electricity, recharge, subscriptions",
            "expense_type": "Personal",
        },
        {
            "name": "Savings & Investment",
            "description": "Savings, stocks, crypto",
            "expense_type": "Personal",
        },
        {
            "name": "Loans & EMI",
            "description": "Loan repayments",
            "expense_type": "Personal",
        },
        {
            "name": "Insurance",
            "description": "Health, life, vehicle insurance",
            "expense_type": "Personal",
        },
        # Household
        {
            "name": "Household Items",
            "description": "Cleaning, kitchen supplies",
            "expense_type": "Household",
        },
        {
            "name": "Home Decor",
            "description": "Furniture and decoration",
            "expense_type": "Household",
        },
        {
            "name": "Appliances",
            "description": "Electronics and home devices",
            "expense_type": "Household",
        },
        # Lifestyle
        {
            "name": "Clothing",
            "description": "Clothes and fashion",
            "expense_type": "Lifestyle",
        },
        {
            "name": "Footwear",
            "description": "Shoes, sandals",
            "expense_type": "Lifestyle",
        },
        {
            "name": "Personal Care",
            "description": "Daily grooming products",
            "expense_type": "Lifestyle",
        },
        {
            "name": "Beauty & Skincare",
            "description": "Cosmetics and skincare",
            "expense_type": "Lifestyle",
        },
        {
            "name": "Gym & Fitness",
            "description": "Gym, workouts, supplements",
            "expense_type": "Lifestyle",
        },
        {
            "name": "Sports",
            "description": "Sports and activities",
            "expense_type": "Lifestyle",
        },
        {
            "name": "Entertainment",
            "description": "Movies, OTT, games",
            "expense_type": "Lifestyle",
        },
        {
            "name": "Travel",
            "description": "Trips, tickets, hotels",
            "expense_type": "Lifestyle",
        },
        # Kids / Family Lifestyle
        {
            "name": "Kids Expenses",
            "description": "Toys, school items",
            "expense_type": "Kids",
        },
        {
            "name": "Childcare",
            "description": "Babysitting, daycare",
            "expense_type": "Kids",
        },
        # General / Neutral
        {
            "name": "Accessories",
            "description": "Bags, watches, etc.",
            "expense_type": "General",
        },
        {
            "name": "Salon & Grooming",
            "description": "Haircut, spa, grooming",
            "expense_type": "General",
        },
        {
            "name": "Gifts & Donations",
            "description": "Gifts, charity",
            "expense_type": "General",
        },
        {
            "name": "Miscellaneous",
            "description": "Other uncategorized expenses",
            "expense_type": "General",
        },
    ]
    for cat in static_categories:
        ExpenseCategory.objects.get_or_create(
            name=cat["name"], defaults={"description": cat["description"]}
        )


class Migration(migrations.Migration):
    dependencies = [
        ("expense", "0002_expense_expense_type"),
    ]

    operations = [
        migrations.RunPython(default_category),
    ]
