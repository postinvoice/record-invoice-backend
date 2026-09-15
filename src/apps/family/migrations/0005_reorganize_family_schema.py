# Generated migration for reorganizing family schema safely without data loss

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("family", "0004_familycategory"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    """
                    CREATE SCHEMA IF NOT EXISTS family_data;
                    DO $$
                    BEGIN
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'family_member') THEN
                            ALTER TABLE "account_data"."family_member" SET SCHEMA "family_data";
                        END IF;
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'family_transaction') THEN
                            ALTER TABLE "account_data"."family_transaction" SET SCHEMA "family_data";
                        END IF;
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'family_investment') THEN
                            ALTER TABLE "account_data"."family_investment" SET SCHEMA "family_data";
                        END IF;
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'family_budget') THEN
                            ALTER TABLE "account_data"."family_budget" SET SCHEMA "family_data";
                        END IF;
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'family_category') THEN
                            ALTER TABLE "account_data"."family_category" SET SCHEMA "family_data";
                        END IF;
                    END $$;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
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
            ],
        ),
    ]
