# Generated migration for reorganizing friends schema safely without data loss

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("friends", "0001_initial"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    """
                    CREATE SCHEMA IF NOT EXISTS friends_data;
                    DO $$
                    BEGIN
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'friend_group') THEN
                            ALTER TABLE "account_data"."friend_group" SET SCHEMA "friends_data";
                        END IF;
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'friend_member') THEN
                            ALTER TABLE "account_data"."friend_member" SET SCHEMA "friends_data";
                        END IF;
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'friend_expense') THEN
                            ALTER TABLE "account_data"."friend_expense" SET SCHEMA "friends_data";
                        END IF;
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'friend_expense_share') THEN
                            ALTER TABLE "account_data"."friend_expense_share" SET SCHEMA "friends_data";
                        END IF;
                        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'account_data' AND table_name = 'friend_settlement') THEN
                            ALTER TABLE "account_data"."friend_settlement" SET SCHEMA "friends_data";
                        END IF;
                    END $$;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.AlterModelTable(
                    name="friendgroup",
                    table='"friends_data"."friend_group"',
                ),
                migrations.AlterModelTable(
                    name="friendmember",
                    table='"friends_data"."friend_member"',
                ),
                migrations.AlterModelTable(
                    name="friendexpense",
                    table='"friends_data"."friend_expense"',
                ),
                migrations.AlterModelTable(
                    name="friendexpenseshare",
                    table='"friends_data"."friend_expense_share"',
                ),
                migrations.AlterModelTable(
                    name="friendsettlement",
                    table='"friends_data"."friend_settlement"',
                ),
            ],
        ),
    ]
