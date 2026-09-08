import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('account', '0012_user_active_organization_userportfolio_created_at_and_more'),
    ]

    operations = [
        # Step 1: Rename the physical DB table using raw SQL.
        # PostgreSQL's RENAME TO only accepts a bare table name (no schema prefix),
        # so we cannot use Django's AlterModelTable directly here.
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql='ALTER TABLE IF EXISTS "account_data"."user_protfolio" RENAME TO "organization";',
                    reverse_sql='ALTER TABLE IF EXISTS "account_data"."organization" RENAME TO "user_protfolio";',
                ),
            ],
            state_operations=[
                # Rename model in Django's migration state so subsequent operations
                # (and future migrations) refer to the new name.
                migrations.RenameModel(
                    old_name='UserPortfolio',
                    new_name='Organization',
                ),
                # Update db_table in Django's state to match the renamed table.
                migrations.AlterModelTable(
                    name='organization',
                    table='"account_data"."organization"',
                ),
            ],
        ),

        # Step 2: Update field defaults / metadata (no DB impact on data).
        migrations.AlterField(
            model_name='organization',
            name='name',
            field=models.CharField(default='Default Organization', max_length=255),
        ),
        migrations.AlterField(
            model_name='organization',
            name='user',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='organizations',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
