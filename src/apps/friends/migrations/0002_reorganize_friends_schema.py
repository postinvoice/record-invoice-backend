# Generated migration for reorganizing friends schema

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("friends", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            "CREATE SCHEMA IF NOT EXISTS friends_data;",
            reverse_sql=migrations.RunSQL.noop,
        ),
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
    ]
