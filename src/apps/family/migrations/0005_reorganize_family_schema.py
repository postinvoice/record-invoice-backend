# Generated migration for reorganizing family schema

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("family", "0004_familycategory"),
    ]

    operations = [
        migrations.RunSQL(
            "CREATE SCHEMA IF NOT EXISTS family_data;",
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.AlterModelTable(
            name="familymember",
            table='"family_data"."family_member"',
        ),
        migrations.AlterModelTable(
            name="familytransaction",
            table='"family_data"."family_transaction"',
        ),
        migrations.AlterModelTable(
            name="familyinvestment",
            table='"family_data"."family_investment"',
        ),
        migrations.AlterModelTable(
            name="familybudget",
            table='"family_data"."family_budget"',
        ),
        migrations.AlterModelTable(
            name="familycategory",
            table='"family_data"."family_category"',
        ),
    ]
