from django.db import migrations

def create_default_liability_categories(apps, schema_editor):
    try:
        UserPortfolio = apps.get_model("account", "Organization")
    except LookupError:
        UserPortfolio = apps.get_model("account", "UserPortfolio")
    LiabilityCategory = apps.get_model("finance", "LiabilityCategory")

    default_categories = [
        {"name": "Bank Loan", "description": "Long-term or short-term loans from banks", "color": "#1E88E5"},
        {"name": "Accounts Payable", "description": "Outstanding payments owed to suppliers/vendors", "color": "#FB8C00"},
        {"name": "Personal Debt", "description": "Loans from family, friends, or other individuals", "color": "#8E24AA"},
        {"name": "Credit Cards", "description": "Outstanding balances on credit cards", "color": "#E53935"},
        {"name": "Tax Payable", "description": "VAT, Income Tax, or other government taxes owed", "color": "#00ACC1"},
        {"name": "Other Liabilities", "description": "Miscellaneous loans or financial obligations", "color": "#757575"},
    ]

    for portfolio in UserPortfolio.objects.all():
        for cat in default_categories:
            LiabilityCategory.objects.get_or_create(
                user=portfolio.user,
                port=portfolio,
                name=cat["name"],
                defaults={
                    "description": cat["description"],
                    "color": cat["color"],
                }
            )

def reverse_default_liability_categories(apps, schema_editor):
    LiabilityCategory = apps.get_model("finance", "LiabilityCategory")
    Liability = apps.get_model("finance", "Liability")
    default_names = ["Bank Loan", "Accounts Payable", "Personal Debt", "Credit Cards", "Tax Payable", "Other Liabilities"]
    for cat in LiabilityCategory.objects.filter(name__in=default_names):
        if not Liability.objects.filter(category=cat).exists():
            cat.delete()

class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0006_alter_liability_options_and_more'),
    ]

    operations = [
        migrations.RunPython(create_default_liability_categories, reverse_default_liability_categories),
    ]
